#!/usr/bin/env ruby
# frozen_string_literal: true

# Aggregate every expected long-smoke chunk before direct/local synthesis.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_prepare_long_smoke.rb PROJECT_ROOT MODEL BLIND_PACKAGE_ID' unless ARGV.length == 3
project, model, blind_id = ARGV
root = File.join(project, '21_model_development')
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v5.json')))
record = manifest['records'].find { |row| row['blind_package_id'] == blind_id }
raise 'unknown long-smoke package' unless record && record['chunk_count'] > 1
work_paths = Dir.glob(File.join(root, 'work', 'chunks_v5', blind_id, 'chunk_*.json')).sort
raise 'chunk work count mismatch' unless work_paths.length == record['chunk_count']
response_dir = File.join(root, 'results', 'responses', model, 'long_smoke_v5', blind_id)
response_paths = Dir.glob(File.join(response_dir, 'chunk_*.json')).sort
expected_names = work_paths.map { |path| File.basename(path) }
raise 'chunk response set mismatch' unless response_paths.map { |path| File.basename(path) }.sort == expected_names.sort
candidates = []
source_hashes = {}
work_paths.each_with_index do |work_path, index|
  work = JSON.parse(File.binread(work_path))
  raise 'chunk sequence mismatch' unless work['chunk_sequence'] == index
  response_path = File.join(response_dir, File.basename(work_path))
  response = JSON.parse(File.binread(response_path))
  raise 'response package mismatch' unless response['blind_package_id'] == blind_id
  raise 'response stage mismatch' unless response['stage'] == 'chunk'
  raise 'response sequence mismatch' unless response['chunk_sequence'] == index
  request = response['request'] || response['request_metadata']
  prompt = request && request.dig('input', 'prompt')
  raise 'prompt transport mismatch' unless prompt == work['prompt'] && Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  ModelV5.verify_response_format!(request, work)
  status = response['status'] || response.dig('raw_response', 'status')
  raise "provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
  ModelV5.verify_provider_completion!(response)
  candidates << ModelV5.parse_chunk_candidate(ModelV5.response_text(response), work)
  source_hashes[format('chunk_%06d', index)] = Digest::SHA256.file(response_path).hexdigest
end
public_input = JSON.parse(File.binread(File.join(root, 'inputs_v5', record['public_input_path'])))
filename = "#{record['instance_id']}#{record['pool_id'] == 'R1' ? '.traj' : '.json'}"
trajectory_candidates = [
  File.join(project, '19_stratified_design', 'assets', 'downloads', record['run_id'], record['instance_id'], 'trajectory', filename),
  File.join(project, '20_v_enriched_extension', 'assets', 'downloads', record['run_id'], record['instance_id'], 'trajectory', filename)
]
trajectory_path = trajectory_candidates.find { |path| File.file?(path) && !File.symlink?(path) } || trajectory_candidates.last
if public_input['trajectory_sha256']
  raise 'native trajectory changed after input freeze' unless File.file?(trajectory_path) && Digest::SHA256.file(trajectory_path).hexdigest == public_input['trajectory_sha256']
end
first_work = JSON.parse(File.binread(work_paths.first))
public_shared = {
  'blind_package_id' => blind_id, 'chunk_count' => candidates.length,
  'expected_chunk_count' => record['chunk_count'], 'missing_chunks' => [],
  'stream_sha256' => first_work['stream_sha256'], 'candidates' => candidates,
  'task' => first_work['task'], 'parse_status' => first_work['parse_status']
}
ModelV5.inject_terminal!(public_shared, public_input, work_paths)
work_dir = File.join(root, 'work', 'long_synthesis_v5', model, blind_id)
FileUtils.mkdir_p(work_dir)
{
  'direct' => ModelV5::FINAL_INSTRUCTION,
  'local' => ModelV5::LOCAL_INSTRUCTION
}.each do |stage, instruction|
  prompt = instruction + "\nBEGIN_SYNTHESIS_INPUT\n" + JSON.generate(public_shared) + "\nEND_SYNTHESIS_INPUT\n"
  output = public_shared.merge(ModelV5.patch_provenance(trajectory_path)).merge({
    'schema_version' => 'model_development_synthesis_work_v5', 'stage' => stage,
    'pool_id' => record['pool_id'], 'run_id' => record['run_id'], 'instance_id' => record['instance_id'],
    'trajectory_path' => trajectory_path, 'trajectory_sha256' => public_input['trajectory_sha256'],
    'response_format' => ModelV5.synthesis_response_format(stage, public_shared['candidates']),
    'response_format_sha256' => Digest::SHA256.hexdigest(JSON.generate(ModelV5.synthesis_response_format(stage, public_shared['candidates']))),
    'seed' => 20_261_126, 'max_tokens' => 4096, 'temperature' => 0.0,
    'prompt' => prompt, 'prompt_sha256' => Digest::SHA256.hexdigest(prompt),
    'source_chunk_response_sha256' => source_hashes, 'source_model' => model
  })
  path = File.join(work_dir, "#{stage}.json")
  raise "refusing to overwrite synthesis work: #{path}" if File.exist?(path)
  File.write(path, JSON.pretty_generate(output) + "\n")
end
puts JSON.generate({ status: 'LONG_SYNTHESIS_WORK_READY', blind_package_id: blind_id, chunks: candidates.length, model: model })
