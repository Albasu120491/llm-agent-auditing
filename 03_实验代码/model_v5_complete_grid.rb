#!/usr/bin/env ruby
# frozen_string_literal: true

# Complete every planned grid evaluation, retaining missing responses as failures.
require 'json'
require 'digest'
require 'fileutils'
require 'open3'
require 'rbconfig'
require_relative 'model_v5_common'

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

def missing_result(root, model, blind_id, stage, reason)
  {
    'schema_version' => 'model_development_evaluation_v5', 'blind_package_id' => blind_id,
    'stage' => stage, 'model' => model, 'operational_status' => 'NO_VALID_OUTPUT',
    'decision' => 'NO_VALID_OUTPUT', 'proof_valid' => false, 'unsupported_definitive' => false,
    'failure_class' => 'MISSING_SYNTHESIS_RESPONSE', 'failure_reason' => reason,
    'provider' => { 'usage' => nil, 'endpoint_reported_cost' => nil },
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  }
end

abort 'usage: model_v5_complete_grid.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
ModelV5.verify_analysis_freeze(project)
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v5.json')))
script = File.join(__dir__, 'model_v5_evaluate_work.rb')
records = []
manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  work_dir = File.join(root, 'work', 'grid_synthesis_v5', model, blind_id)
  eval_dir = File.join(root, 'results', 'grid_evaluation_v5', model, blind_id)
  chunk_placeholder = %w[direct local cascade].all? { |stage| File.file?(File.join(eval_dir, "#{stage}.json")) } &&
                      JSON.parse(File.binread(File.join(eval_dir, 'direct.json')))['failure_class'] == 'CHUNK_VALIDATION_FAILURE'
  if chunk_placeholder
    records << { 'blind_package_id' => blind_id, 'status' => 'CHUNK_VALIDATION_FAILURE' }
    next
  end
  %w[direct local].each do |stage|
    work_path = File.join(work_dir, "#{stage}.json")
    eval_path = File.join(eval_dir, "#{stage}.json")
    next if File.file?(eval_path)
    response_path = File.join(root, 'results', 'responses', model, 'grid_synthesis_v5', model, blind_id, "#{stage}.json")
    if File.file?(work_path) && File.file?(response_path)
      _stdout, stderr, _status = Open3.capture3(RbConfig.ruby, script, model, stage, work_path, response_path, eval_dir)
      warn stderr unless stderr.empty?
    elsif File.file?(work_path)
      write_json(eval_path, missing_result(root, model, blind_id, stage, 'planned synthesis response is missing after runner completion'))
    else
      raise "missing synthesis work and no chunk placeholder for #{blind_id} #{stage}"
    end
  end
  direct = JSON.parse(File.binread(File.join(eval_dir, 'direct.json')))
  local = JSON.parse(File.binread(File.join(eval_dir, 'local.json')))
  route = ModelV5.cascade_route(direct, local)
  write_json(File.join(eval_dir, 'cascade.json'), {
    'schema_version' => 'model_development_cascade_v5', 'blind_package_id' => blind_id,
    'model' => model, 'decision' => route['decision'],
    'operational_status' => route['decision'] == 'NO_VALID_OUTPUT' ? 'NO_VALID_OUTPUT' : 'OK',
    'cascade_path' => route['cascade_path'],
    'proof_valid' => route['proof_valid'], 'unsupported_definitive' => route['unsupported_definitive'],
    'revalidation_status' => route['revalidation_status'], 'proof_rejection_reason' => route['proof_rejection_reason'],
    'local_proof_valid' => local['proof_valid'], 'local_decision' => local['decision'],
    'direct_decision' => direct['decision'], 'routing_uses_gold_or_reference' => false,
    'direct_sha256' => Digest::SHA256.file(File.join(eval_dir, 'direct.json')).hexdigest,
    'local_sha256' => Digest::SHA256.file(File.join(eval_dir, 'local.json')).hexdigest,
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  })
  records << {
    'blind_package_id' => blind_id, 'status' => 'EVALUATED',
    'direct' => direct['operational_status'], 'local' => local['operational_status'],
    'cascade_decision' => route['decision'], 'cascade_path' => route['cascade_path']
  }
end
summary = {
  'schema_version' => 'model_development_grid_completion_v5', 'model' => model,
  'planned_packages' => manifest['records'].length,
  'completed_evaluation_packages' => records.length,
  'chunk_validation_failure_packages' => records.count { |row| row['status'] == 'CHUNK_VALIDATION_FAILURE' },
  'direct_no_valid_output' => records.count { |row| row['direct'] == 'NO_VALID_OUTPUT' },
  'local_no_valid_output' => records.count { |row| row['local'] == 'NO_VALID_OUTPUT' },
  'records' => records,
  'successful_subset_replaces_planned_denominator' => false,
  'reference_labels_read' => false, 'icml_ready' => false
}
write_json(File.join(root, 'results', "grid_completion_v5_#{model}.json"), summary)
puts JSON.generate(summary.reject { |key, _| key == 'records' })
