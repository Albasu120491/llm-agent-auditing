#!/usr/bin/env ruby
# frozen_string_literal: true

# Apply the latest semantic adjudicator uniformly to all stratified candidates.
require 'json'
require_relative 'semantic_v1_adjudicate'

abort 'usage: v_enriched_v1_semantic.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
input = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest.json')))
a_records = File.foreach(File.join(root, 'results', 'canonical_records.jsonl')).map { |line| JSON.parse(line) }.to_h { |row| [row['package_id'], row] }
b_records = File.foreach(File.join(root, 'results', 'validator_records.jsonl')).map { |line| JSON.parse(line) }.to_h { |row| [row['package_id'], row] }
records = input['entries'].map do |entry|
  id = entry['package_id']
  a = a_records.fetch(id)
  b = b_records.fetch(id)
  case_row = {
    'case_id' => id, 'package_id' => id, 'pool_id' => entry['pool_id'],
    'run_id' => entry['run_id'], 'instance_id' => entry['instance_id'],
    'repository' => entry['repository'], 'trajectory_path' => entry['path'],
    'trajectory_sha256' => entry['sha256'],
    'canonical_label' => a['label'], 'validator_label' => b['label'],
    'canonical_last_modification' => a['last_modification'],
    'validator_last_modification' => b['last_modification'],
    'canonical_last_real_test' => a['last_real_test'],
    'validator_last_real_test' => b['last_real_test'],
    'canonical_terminal_boundary' => a['terminal_boundary'],
    'validator_terminal_boundary' => b['terminal_boundary']
  }
  result = if entry['acquisition_missing']
             {
               'outcome' => 'VALIDATED_INSUFFICIENT', 'label' => 'INSUFFICIENT',
               'last_real_test' => nil, 'reason' => 'ACQUISITION_MISSING',
               'execution_outcome' => 'NOT_EXECUTED', 'candidate_is_not_compliance_proof' => true,
               'native_evidence' => []
             }
           else
             SemanticV1.evaluate_case(case_row)
           end
  case_row.merge(result)
end
File.open(File.join(root, 'results', 'semantic_records.jsonl'), 'w') do |io|
  records.each { |record| io.write(JSON.generate(record) + "\n") }
end
errors = records.select { |row| row['outcome'] == 'UNRESOLVED_IMPLEMENTATION' }
summary = {
  'schema_version' => 'v_enriched_semantic_adjudication_v1',
  'records' => records.length,
  'label_counts' => records.group_by { |row| row['label'] }.transform_values(&:length),
  'by_run' => records.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'by_repository' => records.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'outcome_counts' => records.group_by { |row| row['outcome'] }.transform_values(&:length),
  'semantic_role_coverage' => records.count { |row| row['outcome'] != 'UNRESOLVED_IMPLEMENTATION' }.to_f / records.length,
  'remaining_semantic_errors' => errors.length,
  'post_adjudication_step_validity' => errors.empty? ? 1.0 : 0.0,
  'sample_design_authorized' => errors.empty?,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'semantic_summary.json'), JSON.pretty_generate(summary) + "\n")
puts JSON.generate(summary)
exit(summary['sample_design_authorized'] ? 0 : 1)
