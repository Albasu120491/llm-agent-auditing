#!/usr/bin/env ruby
# frozen_string_literal: true

# Prepare public, hash-bound chunk work with explicit sequence and digest metadata.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v4_common'

abort 'usage: model_v4_prepare_chunks.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '21_model_development')
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v2.json')))
work_root = File.join(root, 'work', 'chunks_v4')
manifest_output = File.join(root, 'work', 'chunk_manifest_v4.json')
abort 'refusing to overwrite v3 chunk work' if File.exist?(manifest_output) || File.exist?(work_root)
FileUtils.mkdir_p(work_root)
works = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  public_input = JSON.parse(File.binread(File.join(root, 'inputs_v2', 'public', blind_id, 'public_input.json')))
  ordinals = {}
  File.foreach(File.join(root, 'inputs_v2', 'public', blind_id, 'canonical_events.ndjson')) do |line|
    event = JSON.parse(line)
    raise "duplicate event ID: #{event['event_id']}" if ordinals.key?(event['event_id'])
    ordinals[event['event_id']] = event['ordinal']
  end
  public_input['chunks'].each_with_index do |chunk_info, index|
    chunk = JSON.parse(File.binread(File.join(root, 'inputs_v2', 'public', blind_id, chunk_info['path'])))
    raise 'chunk sequence mismatch' unless chunk['sequence'] == index
    raise 'chunk digest mismatch' unless Digest::SHA256.hexdigest(chunk['text']) == chunk['sha256']
    metadata = JSON.generate({ 'chunk_sequence' => index, 'chunk_sha256' => chunk['sha256'] })
    prompt = ModelV4::CHUNK_INSTRUCTION + "\nCHUNK_METADATA\n" + metadata + "\nBEGIN_EVIDENCE_CHUNK\n" + chunk['text'] + "END_EVIDENCE_CHUNK\n"
    work = {
      'schema_version' => 'model_development_chunk_work_v4',
      'blind_package_id' => blind_id, 'stage' => 'chunk', 'chunk_sequence' => index,
      'task' => public_input['task'], 'parse_status' => public_input['parse_status'],
      'stream_sha256' => public_input['stream_sha256'], 'chunk_sha256' => chunk['sha256'],
      'event_ordinals' => ordinals,
      'response_format' => ModelV4::RESPONSE_FORMATS['chunk'],
      'response_format_sha256' => Digest::SHA256.hexdigest(JSON.generate(ModelV4::RESPONSE_FORMATS['chunk'])),
      'seed' => 20_261_126, 'max_tokens' => 4096,
      'temperature' => 0.0, 'prompt' => prompt, 'prompt_sha256' => Digest::SHA256.hexdigest(prompt)
    }
    path = File.join(work_root, blind_id, format('chunk_%06d.json', index))
    FileUtils.mkdir_p(File.dirname(path))
    File.write(path, JSON.pretty_generate(work) + "\n")
    works << work
  end
end
smoke_record = manifest['records'].find { |record| record['chunk_count'] == 1 }
abort 'no single-chunk smoke package' unless smoke_record
smoke = works.find { |work| work['blind_package_id'] == smoke_record['blind_package_id'] }
File.write(File.join(root, 'work', 'smoke_chunk_work_v4.json'), JSON.pretty_generate(smoke) + "\n")
summary = {
  'schema_version' => 'model_development_chunk_manifest_v4', 'count' => works.length,
  'smoke_blind_package_id' => smoke['blind_package_id'], 'smoke_chunk_sha256' => smoke['chunk_sha256'],
  'smoke_prompt_sha256' => smoke['prompt_sha256'],
  'input_manifest_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'input_manifest_v2.json')).hexdigest,
  'implementation_sha256' => Digest::SHA256.file(__FILE__).hexdigest,
  'common_sha256' => Digest::SHA256.file(File.join(__dir__, 'model_v4_common.rb')).hexdigest,
  'supersedes_v1_reason' => 'v1 omitted chunk_sha256 from the prompt and remapped native R2 ordinals',
  'supersedes_v2_reason' => 'v2 prescribed five keys; v3 explicitly requires top-level chunk_sha256 as a sixth key',
  'supersedes_v3_reason' => 'v3 had prompt/schema failures and allowed C without terminal; v4 requires terminal and guided JSON',
  'icml_ready' => false
}
File.write(manifest_output, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ chunk_work: works.length, smoke_blind_package_id: smoke['blind_package_id'], smoke_prompt_sha256: smoke['prompt_sha256'] })
