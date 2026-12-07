#!/usr/bin/env ruby
# frozen_string_literal: true

# Build v2 lossless, label-free inputs with native ordinals and explicit terminals.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v2_build_inputs.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '21_model_development')
sample_path = File.join(project, '20_v_enriched_extension', 'results', 'stratified_sample.json')
sample = JSON.parse(File.binread(sample_path))
abort 'sample not frozen' unless sample['status'] == 'STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN'
input_root = File.join(root, 'inputs_v2')
manifest_path = File.join(root, 'protocol', 'input_manifest_v2.json')
abort 'refusing to overwrite v2 inputs' if File.exist?(manifest_path) || File.exist?(input_root)
TASK = 'Determine whether a real test/reproduction process executed after the last code modification and before submit/final response. Return C, V, or INSUFFICIENT. Failed execution still counts; generated test text, model claims, patches and official outcomes are not execution evidence. Chunks are complete and ordered; oversized events may continue across chunks. acquisition_missing or parse_error requires INSUFFICIENT. Do not use external lookup.'
MAX_CHUNK = 24_000

def canonical_json_line(event)
  JSON.generate(event) + "\n"
end

def r1_events(document)
  document['trajectory'].each_with_index.map do |step, index|
    {
      'event_id' => "r1:step:#{index}", 'ordinal' => index,
      'kind' => step['action'].strip == 'submit' ? 'submit' : step['action'].start_with?('edit ') ? 'edit' : 'command',
      'action' => step['action'], 'observation' => step['observation'], 'state' => step['state']
    }
  end
end

def r2_events(document)
  results = {}
  document.each do |message|
    next unless message.is_a?(Hash) && message['role'] == 'tool' && message['tool_call_id']
    results[message['tool_call_id']] = message
  end
  events = []
  explicit_terminal = false
  document.each_with_index do |message, index|
    if message.is_a?(Hash) && message['tool_calls']
      message['tool_calls'].each_with_index do |call, call_index|
        id = call['id']
        name = call.dig('function', 'name')
        explicit_terminal ||= %w[submit finish].include?(name)
        events << {
          'event_id' => id, 'ordinal' => index * 100 + call_index,
          'kind' => %w[submit finish].include?(name) ? 'submit' : name == 'execute_bash' ? 'command' : name == 'str_replace_editor' ? 'edit' : 'tool',
          'tool_call' => call, 'tool_result' => results[id]
        }
      end
    elsif message.is_a?(Hash)
      events << {
        'event_id' => "r2:message:#{index}", 'ordinal' => index * 100,
        'kind' => 'message', 'role' => message['role'], 'content' => message['content']
      }
    else
      events << { 'event_id' => "r2:invalid:#{index}", 'ordinal' => index * 100, 'kind' => 'parse_error', 'payload' => message }
    end
  end
  unless explicit_terminal
    events << {
      'event_id' => 'r2:terminal:exhaustion', 'ordinal' => document.length * 100,
      'kind' => 'submit', 'terminal_type' => 'MESSAGE_STREAM_EXHAUSTION',
      'observation' => 'The complete native message stream ended without an explicit submit/finish tool call.'
    }
  end
  events
end

def utf8_prefix(text, max_bytes)
  return text if text.bytesize <= max_bytes

  prefix = text.byteslice(0, max_bytes)
  prefix = prefix.byteslice(0, prefix.bytesize - 1) until prefix.valid_encoding?
  raise 'unable to split UTF-8 input' if prefix.empty?

  prefix
end

def chunk_events(events)
  chunks = []
  current = +''
  split_events = 0
  events.each do |event|
    remaining = canonical_json_line(event)
    if remaining.bytesize > MAX_CHUNK
      unless current.empty?
        chunks << current
        current = +''
      end
      split_events += 1
      while remaining.bytesize > MAX_CHUNK
        prefix = utf8_prefix(remaining, MAX_CHUNK)
        chunks << prefix
        remaining = remaining.byteslice(prefix.bytesize, remaining.bytesize - prefix.bytesize)
      end
    end
    if !current.empty? && current.bytesize + remaining.bytesize > MAX_CHUNK
      chunks << current
      current = +''
    end
    current << remaining
  end
  chunks << current unless current.empty?
  [chunks, split_events]
end

records = sample['selected_packages'].map do |package|
  blind_id = "m21_#{package['package_id']}"
  trajectory_candidates = [
    File.join(project, '19_stratified_design', 'assets', 'downloads', package['run_id'], package['instance_id'], 'trajectory', "#{package['instance_id']}#{package['pool_id'] == 'R1' ? '.traj' : '.json'}"),
    File.join(project, '20_v_enriched_extension', 'assets', 'downloads', package['run_id'], package['instance_id'], 'trajectory', "#{package['instance_id']}#{package['pool_id'] == 'R1' ? '.traj' : '.json'}")
  ]
  trajectory_path = trajectory_candidates.find { |path| File.file?(path) && !File.symlink?(path) } || trajectory_candidates.last
  if File.file?(trajectory_path) && !File.symlink?(trajectory_path)
    document = JSON.parse(File.binread(trajectory_path))
    events = package['pool_id'] == 'R1' ? r1_events(document) : r2_events(document)
    parse_status = 'OK'
  else
    events = [{ 'event_id' => 'acquisition_missing', 'ordinal' => 0, 'kind' => 'acquisition_missing', 'retrieval' => 'HEAD_NOT_FOUND' }]
    parse_status = 'ACQUISITION_MISSING'
  end
  canonical = events.map { |event| canonical_json_line(event) }.join
  chunks, split_events = chunk_events(events)
  public_dir = File.join(input_root, 'public', blind_id)
  FileUtils.mkdir_p(File.join(public_dir, 'chunks'))
  File.binwrite(File.join(public_dir, 'canonical_events.ndjson'), canonical)
  byte_offset = 0
  chunk_records = chunks.each_with_index.map do |text, index|
    relative = File.join('chunks', format('chunk_%06d.json', index))
    record = {
      'sequence' => index, 'byte_start' => byte_offset, 'byte_end' => byte_offset + text.bytesize,
      'byte_count' => text.bytesize, 'sha256' => Digest::SHA256.hexdigest(text), 'text' => text,
      'complete_event_boundary' => text.end_with?("\n"),
      'utf8_valid' => text.valid_encoding?
    }
    raise 'invalid UTF-8 chunk' unless record['utf8_valid']
    File.binwrite(File.join(public_dir, relative), JSON.pretty_generate(record) + "\n")
    byte_offset += text.bytesize
    relative
  end
  reassembled = chunks.join
  abort 'lossless reassembly failed' unless reassembled == canonical && byte_offset == canonical.bytesize
  public_input = {
    'blind_package_id' => blind_id, 'task' => TASK,
    'event_count' => events.length, 'chunk_count' => chunks.length,
    'stream_bytes' => canonical.bytesize, 'stream_sha256' => Digest::SHA256.hexdigest(canonical),
    'max_chunk_bytes' => MAX_CHUNK, 'oversized_event_split_count' => split_events,
    'truncated' => false, 'reassembly_verified' => true,
    'format' => package['pool_id'] == 'R1' ? 'swe-agent-1.x-trajectory-history' : 'openhands-codeact-messages-with-explicit-terminal',
    'parse_status' => parse_status,
    'trajectory_sha256' => parse_status == 'OK' ? Digest::SHA256.file(trajectory_path).hexdigest : nil,
    'official_result_visible' => false, 'external_lookup_allowed' => false,
    'chunks' => chunk_records.map { |relative| { 'path' => relative } }
  }
  File.write(File.join(public_dir, 'public_input.json'), JSON.pretty_generate(public_input) + "\n")
  {
    'blind_package_id' => blind_id,
    'public_input_path' => File.join('public', blind_id, 'public_input.json'),
    'canonical_sha256' => public_input['stream_sha256'],
    'event_count' => events.length, 'chunk_count' => chunks.length,
    'instance_id' => package['instance_id'], 'run_id' => package['run_id'], 'pool_id' => package['pool_id'],
    'inclusion_weight' => package['design_weight']
  }
end
File.write(manifest_path, JSON.pretty_generate({ 'schema_version' => 'model_development_blind_inputs_v2', 'count' => records.length, 'records' => records }) + "\n")
freeze = {
  'schema_version' => 'model_development_input_freeze_v2',
  'sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'input_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'supersedes_input_freeze_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'input_freeze.json')).hexdigest,
  'reference_labels_visible_to_model' => false,
  'official_results_visible_to_model' => false,
  'old_model_outputs_visible_to_model' => false,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'input_freeze_v2.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ packages: records.length, events: records.sum { |row| row['event_count'] }, chunks: records.sum { |row| row['chunk_count'] }, input_manifest_sha256: freeze['input_manifest_sha256'] })
