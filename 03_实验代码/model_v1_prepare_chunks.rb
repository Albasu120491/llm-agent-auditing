#!/usr/bin/env ruby
# frozen_string_literal: true

# Prepare public, hash-bound direct-chunk work for development evaluation.
require 'json'
require 'digest'
require 'fileutils'

CHUNK_INSTRUCTION = <<~TEXT
  You are one chunk-level evidence extractor in an independent blind audit.
  Return exactly one compact raw JSON object. The first character must be { and the last
  character must be }. Never use markdown, code fences, comments, or prose outside JSON.
  The object has exactly chunk_sequence, candidate_modifications, candidate_real_tests,
  candidate_submits, warnings. Do not return a VT label.
  A candidate reference has exactly event_id, chunk_sha256, ordinal, evidence_note.
  Keep each evidence_note under 160 characters and warnings under 8 short strings.
  Each candidate_real_tests item additionally has execution_outcome, one of PASSED,
  FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN.
  Only include a real test/reproduction when the trajectory contains evidence that a
  process actually ran. Generated test code, a model claim, patch text, or an official
  result is not execution evidence. Failed execution still counts. Use only event IDs
  visible in this chunk and copy this chunk's SHA256 exactly. If an event continues in
  another chunk, cite the chunk containing its event_id. Preserve ambiguity in warnings.
TEXT

abort 'usage: model_v1_prepare_chunks.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '21_model_development')
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest.json')))
work_root = File.join(root, 'work', 'chunks')
FileUtils.mkdir_p(work_root)
works = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  public_input = JSON.parse(File.binread(File.join(root, 'inputs', 'public', blind_id, 'public_input.json')))
  ordinals = {}
  File.foreach(File.join(root, 'inputs', 'public', blind_id, 'canonical_events.ndjson')).each_with_index do |line, index|
    event = JSON.parse(line)
    ordinals[event['event_id']] = index
  end
  public_input['chunks'].each_with_index do |chunk_info, index|
    chunk = JSON.parse(File.binread(File.join(root, 'inputs', 'public', blind_id, chunk_info['path'])))
    prompt = CHUNK_INSTRUCTION + "\nBEGIN_EVIDENCE_CHUNK\n" + chunk['text'] + "END_EVIDENCE_CHUNK\n"
    work = {
      'schema_version' => 'model_development_chunk_work_v1',
      'blind_package_id' => blind_id, 'stage' => 'chunk', 'chunk_sequence' => index,
      'task' => public_input['task'], 'parse_status' => public_input['parse_status'],
      'stream_sha256' => public_input['stream_sha256'], 'chunk_sha256' => chunk['sha256'],
      'event_ordinals' => ordinals, 'seed' => 20_261_126, 'max_tokens' => 4096,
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
File.write(File.join(root, 'work', 'smoke_chunk_work.json'), JSON.pretty_generate(smoke) + "\n")
File.write(File.join(root, 'work', 'chunk_manifest.json'), JSON.pretty_generate({ 'schema_version' => 'model_development_chunk_manifest_v1', 'count' => works.length, 'smoke_blind_package_id' => smoke['blind_package_id'], 'smoke_chunk_sha256' => smoke['chunk_sha256'] }) + "\n")
puts JSON.generate({ chunk_work: works.length, smoke_blind_package_id: smoke['blind_package_id'] })
