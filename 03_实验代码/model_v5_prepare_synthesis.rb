#!/usr/bin/env ruby
# frozen_string_literal: true

# Prepare smoke synthesis only from transport-verified, schema-valid v2 chunks.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_prepare_synthesis.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project = File.expand_path(ARGV[0])
model = ARGV[1]
root = File.join(project, '21_model_development')
response_path = File.join(root, 'results', 'responses', model, 'smoke_v5', 'chunk_000000.json')
abort "missing smoke response: #{response_path}" unless File.file?(response_path)
response = JSON.parse(File.binread(response_path))
work = JSON.parse(File.binread(File.join(root, 'work', 'smoke_chunk_work_v5.json')))
raise 'response package mismatch' unless response['blind_package_id'] == work['blind_package_id']
raise 'response stage mismatch' unless response['stage'] == 'chunk'
raise 'response sequence mismatch' unless response['chunk_sequence'] == work['chunk_sequence']
request = response['request'] || response['request_metadata']
actual_prompt = request && request.dig('input', 'prompt')
raise 'smoke prompt transport mismatch' unless actual_prompt == work['prompt']
raise 'smoke prompt digest mismatch' unless Digest::SHA256.hexdigest(actual_prompt) == work['prompt_sha256']
ModelV5.verify_response_format!(request, work)
status = response['status'] || response.dig('raw_response', 'status')
raise "smoke provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
ModelV5.verify_provider_completion!(response)
text = ModelV5.response_text(response)
candidate = ModelV5.parse_chunk_candidate(text, work)
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v5.json')))
record = manifest['records'].find { |row| row['blind_package_id'] == work['blind_package_id'] }
raise 'unknown smoke package' unless record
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
public_shared = {
  'blind_package_id' => work['blind_package_id'], 'chunk_count' => 1,
  'expected_chunk_count' => 1, 'missing_chunks' => [],
  'stream_sha256' => work['stream_sha256'], 'candidates' => [candidate],
  'task' => work['task'], 'parse_status' => work['parse_status']
}
ModelV5.inject_terminal!(public_shared, public_input, [File.join(root, 'work', 'smoke_chunk_work_v5.json')])
work_dir = File.join(root, 'work', 'synthesis_v5', model, work['blind_package_id'])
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
    'source_prompt_sha256' => work['prompt_sha256'], 'source_response_sha256' => Digest::SHA256.file(response_path).hexdigest,
    'source_model' => model
  })
  path = File.join(work_dir, "#{stage}.json")
  abort "refusing to overwrite synthesis work: #{path}" if File.exist?(path)
  File.write(path, JSON.pretty_generate(output) + "\n")
end
puts JSON.generate({ status: 'SYNTHESIS_WORK_READY', blind_package_id: work['blind_package_id'], candidates: 1, model: model })
