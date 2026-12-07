#!/usr/bin/env ruby
# frozen_string_literal: true

# Validate the complete chunk grid and prepare synthesis only for complete packages.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

def chunk_failure(root, model, blind_id, errors)
  output_dir = File.join(root, 'results', 'grid_evaluation_v5', model, blind_id)
  %w[direct local].each do |stage|
    write_json(File.join(output_dir, "#{stage}.json"), {
      'schema_version' => 'model_development_evaluation_v5', 'blind_package_id' => blind_id,
      'stage' => stage, 'model' => model, 'operational_status' => 'NO_VALID_OUTPUT',
      'decision' => 'NO_VALID_OUTPUT', 'proof_valid' => false, 'unsupported_definitive' => false,
      'failure_class' => 'CHUNK_VALIDATION_FAILURE', 'failure_reason' => errors,
      'provider' => { 'usage' => nil, 'endpoint_reported_cost' => nil },
      'model_calls_by_evaluator' => 0, 'icml_ready' => false
    })
  end
  write_json(File.join(output_dir, 'cascade.json'), {
    'schema_version' => 'model_development_cascade_v5', 'blind_package_id' => blind_id,
    'model' => model, 'decision' => 'NO_VALID_OUTPUT', 'operational_status' => 'NO_VALID_OUTPUT', 'cascade_path' => 'DIRECT_FALLBACK',
    'proof_valid' => false, 'unsupported_definitive' => false,
    'local_proof_valid' => false, 'local_decision' => 'NO_VALID_OUTPUT', 'direct_decision' => 'NO_VALID_OUTPUT',
    'routing_uses_gold_or_reference' => false, 'model_calls_by_evaluator' => 0, 'icml_ready' => false
  })
end

abort 'usage: model_v5_prepare_grid.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
gate_path = File.join(root, 'results', "smoke_gate_v5_#{model}.json")
gate = JSON.parse(File.binread(gate_path))
raise 'smoke gate has not passed' unless gate['passed'] && gate['development_grid_authorized']
ModelV5.verify_analysis_freeze(project)
freeze_path = File.join(root, 'protocol', 'development_grid_v5_freeze.json')
freeze = JSON.parse(File.binread(freeze_path))
raise 'development grid is not authorized' unless freeze['status'] == 'DEVELOPMENT_GRID_AUTHORIZED' && freeze['model'] == model
manifest_path = File.join(root, 'protocol', 'input_manifest_v5.json')
raise 'input manifest changed after grid freeze' unless Digest::SHA256.file(manifest_path).hexdigest == freeze['input_manifest_sha256']
manifest = JSON.parse(File.binread(manifest_path))
summary_records = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  work_paths = Dir.glob(File.join(root, 'work', 'chunks_v5', blind_id, 'chunk_*.json')).sort
  response_dir = File.join(root, 'results', 'responses', model, 'chunks_v5', blind_id)
  response_paths = Dir.glob(File.join(response_dir, 'chunk_*.json')).sort
  errors = []
  errors << 'chunk work count mismatch' unless work_paths.length == record['chunk_count']
  unless response_paths.map { |path| File.basename(path) }.sort == work_paths.map { |path| File.basename(path) }.sort
    errors << 'chunk response set mismatch'
  end
  candidates = []
  source_hashes = {}
  if errors.empty?
    work_paths.each_with_index do |work_path, index|
      work = JSON.parse(File.binread(work_path))
      response_path = File.join(response_dir, File.basename(work_path))
      begin
        raise 'chunk sequence mismatch' unless work['chunk_sequence'] == index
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
        # Missing usage remains null and is handled by accounting, not scientific invalidation.
        candidates << ModelV5.parse_chunk_candidate(ModelV5.response_text(response), work)
        source_hashes[format('chunk_%06d', index)] = Digest::SHA256.file(response_path).hexdigest
      rescue StandardError => error
        errors << "#{File.basename(work_path)}: #{error.class}: #{error.message}"
      end
    end
  end
  if errors.empty?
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
    work_dir = File.join(root, 'work', 'grid_synthesis_v5', model, blind_id)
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
  else
    chunk_failure(root, model, blind_id, errors)
  end
  summary_records << {
    'blind_package_id' => blind_id, 'pool_id' => record['pool_id'],
    'chunk_count' => record['chunk_count'], 'status' => errors.empty? ? 'SYNTHESIS_WORK_READY' : 'NO_VALID_OUTPUT',
    'errors' => errors
  }
end
summary = {
  'schema_version' => 'model_development_chunk_grid_validation_v5', 'model' => model,
  'planned_packages' => manifest['records'].length,
  'synthesis_ready_packages' => summary_records.count { |row| row['status'] == 'SYNTHESIS_WORK_READY' },
  'no_valid_output_packages' => summary_records.count { |row| row['status'] == 'NO_VALID_OUTPUT' },
  'planned_chunks' => manifest['records'].sum { |row| row['chunk_count'] },
  'records' => summary_records,
  'successful_subset_replaces_planned_denominator' => false,
  'reference_labels_read' => false, 'icml_ready' => false
}
write_json(File.join(root, 'results', "grid_chunk_validation_v5_#{model}.json"), summary)
puts JSON.generate(summary.reject { |key, _| key == 'records' })
