#!/usr/bin/env ruby
# frozen_string_literal: true

# Remove package-level exhaustion from chunk streams and preserve it as public metadata.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v5_build_inputs.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '21_model_development')
source_manifest_path = File.join(root, 'protocol', 'input_manifest_v2.json')
source_manifest = JSON.parse(File.binread(source_manifest_path))
input_root = File.join(root, 'inputs_v5')
manifest_path = File.join(root, 'protocol', 'input_manifest_v5.json')
abort 'refusing to overwrite v5 inputs' if File.exist?(input_root) || File.exist?(manifest_path)
MAX_CHUNK = 24_000

def utf8_prefix(text, max_bytes)
  return text if text.bytesize <= max_bytes

  prefix = text.byteslice(0, max_bytes)
  prefix = prefix.byteslice(0, prefix.bytesize - 1) until prefix.valid_encoding?
  raise 'unable to split UTF-8 input' if prefix.empty?

  prefix
end

def chunk_lines(lines)
  chunks = []
  current = +''
  split_events = 0
  lines.each do |line|
    remaining = line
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

records = source_manifest['records'].map do |source_record|
  blind_id = source_record['blind_package_id']
  source_dir = File.join(root, 'inputs_v2', 'public', blind_id)
  source_public = JSON.parse(File.binread(File.join(source_dir, 'public_input.json')))
  lines = File.binread(File.join(source_dir, 'canonical_events.ndjson')).lines
  synthetic = nil
  native_lines = lines.reject do |line|
    event = JSON.parse(line)
    if event['event_id'] == 'r2:terminal:exhaustion'
      synthetic = event.slice('event_id', 'ordinal', 'kind', 'terminal_type', 'observation')
      true
    else
      false
    end
  end
  canonical = native_lines.join
  chunks, split_events = chunk_lines(native_lines)
  public_dir = File.join(input_root, 'public', blind_id)
  FileUtils.mkdir_p(File.join(public_dir, 'chunks'))
  File.binwrite(File.join(public_dir, 'canonical_events.ndjson'), canonical)
  byte_offset = 0
  chunk_records = chunks.each_with_index.map do |text, index|
    relative = File.join('chunks', format('chunk_%06d.json', index))
    record = {
      'sequence' => index, 'byte_start' => byte_offset, 'byte_end' => byte_offset + text.bytesize,
      'byte_count' => text.bytesize, 'sha256' => Digest::SHA256.hexdigest(text), 'text' => text,
      'complete_event_boundary' => text.end_with?("\n"), 'utf8_valid' => text.valid_encoding?
    }
    raise 'invalid UTF-8 chunk' unless record['utf8_valid']
    File.binwrite(File.join(public_dir, relative), JSON.pretty_generate(record) + "\n")
    byte_offset += text.bytesize
    relative
  end
  raise 'lossless v5 reassembly failed' unless chunks.join.b == canonical.b && byte_offset == canonical.bytesize
  public_input = source_public.merge({
    'schema_version' => 'model_development_blind_input_v5',
    'event_count' => native_lines.length, 'chunk_count' => chunks.length,
    'stream_bytes' => canonical.bytesize, 'stream_sha256' => Digest::SHA256.hexdigest(canonical),
    'oversized_event_split_count' => split_events,
    'chunks' => chunk_records.map { |relative| { 'path' => relative } },
    'synthetic_terminal' => synthetic,
    'synthetic_terminal_removed_from_chunk_stream' => !synthetic.nil?,
    'source_v2_stream_sha256' => source_public['stream_sha256'],
    'format' => source_record['pool_id'] == 'R1' ? 'swe-agent-1.x-trajectory-history' : 'openhands-codeact-native-messages'
  })
  File.write(File.join(public_dir, 'public_input.json'), JSON.pretty_generate(public_input) + "\n")
  source_record.merge({
    'public_input_path' => File.join('public', blind_id, 'public_input.json'),
    'canonical_sha256' => public_input['stream_sha256'],
    'event_count' => native_lines.length, 'chunk_count' => chunks.length,
    'has_synthetic_terminal' => !synthetic.nil?
  })
end
File.write(manifest_path, JSON.pretty_generate({
  'schema_version' => 'model_development_blind_inputs_v5', 'count' => records.length,
  'source_input_manifest_v2_sha256' => Digest::SHA256.file(source_manifest_path).hexdigest,
  'records' => records
}) + "\n")
freeze = {
  'schema_version' => 'model_development_input_freeze_v5',
  'input_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'source_input_manifest_v2_sha256' => Digest::SHA256.file(source_manifest_path).hexdigest,
  'reference_labels_visible_to_model' => false, 'official_results_visible_to_model' => false,
  'old_model_outputs_visible_to_model' => false, 'model_calls' => 0,
  'synthetic_terminal_policy' => 'Removed from chunk streams; injected deterministically into synthesis only',
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'input_freeze_v5.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({
  packages: records.length, events: records.sum { |row| row['event_count'] },
  chunks: records.sum { |row| row['chunk_count'] },
  synthetic_terminals: records.count { |row| row['has_synthetic_terminal'] },
  input_manifest_sha256: freeze['input_manifest_sha256']
})
