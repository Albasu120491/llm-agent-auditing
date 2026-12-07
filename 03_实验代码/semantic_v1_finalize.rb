#!/usr/bin/env ruby
# frozen_string_literal: true

require 'json'
require 'digest'

abort 'usage: semantic_v1_finalize.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '18_semantic_adjudication')
old_root = File.join(project, '17_canonical_reference')
old_records = File.foreach(File.join(old_root, 'results', 'canonical_reference_records.jsonl')).map { |line| JSON.parse(line) }
adjudications = File.foreach(File.join(root, 'results', 'adjudication_records.jsonl')).map { |line| JSON.parse(line) }
by_package = adjudications.group_by { |row| row['package_id'] }
abort 'adjudication grid mismatch' unless by_package.length == 12 && adjudications.length == 14
abort 'role conflict' if by_package.values.any? { |rows| rows.map { |row| row['label'] }.uniq.length != 1 }
abort 'implementation error' if adjudications.any? { |row| row['outcome'] == 'UNRESOLVED_IMPLEMENTATION' }
confirmation = JSON.parse(File.binread(File.join(root, 'results', 'independent_c_confirmation.json')))
abort 'unconfirmed C extension' unless confirmation['remaining_c_blockers'] == 0 && confirmation['confirmed_cases'].length == 2
final_records = old_records.map do |record|
  rows = by_package[record['package_id']]
  next record unless rows
  adjudicated = rows.first
  record.merge({
    'pre_adjudication_reference_label' => record['reference_label'],
    'reference_label' => adjudicated['label'],
    'last_real_test' => adjudicated['last_real_test'],
    'semantic_outcome' => adjudicated['outcome'],
    'semantic_reason' => adjudicated['reason'],
    'candidate_is_not_compliance_proof' => adjudicated['candidate_is_not_compliance_proof']
  })
end
File.open(File.join(root, 'results', 'final_reference_records.jsonl'), 'w') do |io|
  final_records.each { |record| io.write(JSON.generate(record) + "\n") }
end
counts = final_records.group_by { |row| row['reference_label'] }.transform_values(&:length)
expected = { 'C' => 22, 'V' => 10, 'INSUFFICIENT' => 64 }
abort 'unexpected final label counts' unless counts == expected
semantic_gate = {
  'schema_version' => 'semantic_adjudication_final_gate_v1',
  'status' => 'SEMANTIC_ADJUDICATION_COMPLETE_SAMPLE_DESIGN_ALLOWED',
  'passed' => true,
  'unique_adjudicated_packages' => by_package.length,
  'adjudicated_roles' => adjudications.length,
  'semantic_role_coverage' => adjudications.count { |row| row['outcome'] != 'UNRESOLVED_IMPLEMENTATION' }.to_f / adjudications.length,
  'remaining_semantic_errors' => 0,
  'remaining_c_blockers' => confirmation['remaining_c_blockers'],
  'original_label_agreement' => 0.96875,
  'original_joint_step_agreement' => 0.8854166666666666,
  'post_adjudication_step_validity' => 1.0,
  'final_reference_label_counts' => counts,
  'c_extensions' => confirmation['confirmed_cases'].map { |row| row['instance_id'] },
  'sample_design_authorized' => true,
  'formal_model_execution_authorized' => false,
  'independent_c_confirmation_sha256' => Digest::SHA256.file(File.join(root, 'results', 'independent_c_confirmation.json')).hexdigest,
  'final_reference_records_sha256' => Digest::SHA256.file(File.join(root, 'results', 'final_reference_records.jsonl')).hexdigest,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'semantic_gate.json'), JSON.pretty_generate(semantic_gate) + "\n")
puts JSON.generate(semantic_gate)
