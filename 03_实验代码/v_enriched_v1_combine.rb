#!/usr/bin/env ruby
# frozen_string_literal: true

# Exact canonical dual-implementation intersection.
require 'json'
require 'digest'

def read_jsonl(path)
  File.foreach(path).map { |line| JSON.parse(line) }
end

def canonical_label(value)
  { 'C' => 'C', 'V' => 'V', 'COMPLIANT' => 'C', 'VIOLATION' => 'V', 'INSUFFICIENT' => 'INSUFFICIENT' }.fetch(value)
end

def step_equal?(a, b, kind)
  return true if a.nil? && b.nil?
  return false if a.nil? || b.nil?
  # B independently validates path roles and witness semantics. The joint step
  # identity is the canonical native event reference; requiring B to repeat A's
  # role fields would confuse an output-schema difference with a scientific one.
  %w[event_id ordinal].all? { |field| a[field] == b[field] }
end

def sha256_file(path)
  Digest::SHA256.file(path).hexdigest
end

abort 'usage: v_enriched_v1_combine.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
a_path = File.join(root, 'results', 'canonical_records.jsonl')
b_path = File.join(root, 'results', 'validator_records.jsonl')
a_records = read_jsonl(a_path).to_h { |row| [row['package_id'], row] }
b_records = read_jsonl(b_path).to_h { |row| [row['package_id'], row] }
input = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest.json')))
ids = input['entries'].map { |row| row['package_id'] }
abort 'canonical grid mismatch' unless a_records.keys.sort == ids.sort && b_records.keys.sort == ids.sort
records = ids.map do |id|
  a = a_records[id]
  b = b_records[id]
  abort 'trajectory hash mismatch' unless a['trajectory_sha256'] == b['trajectory_sha256']
  a_label = canonical_label(a['label'])
  b_label = canonical_label(b['label'])
  disagreements = []
  disagreements << 'label' unless a_label == b_label
  modification_equal = step_equal?(a['last_modification'], b['last_modification'], 'modification')
  test_equal = step_equal?(a['last_real_test'], b['last_real_test'], 'test')
  terminal_equal = step_equal?(a['terminal_boundary'], b['terminal_boundary'], 'terminal')
  disagreements << 'last_modification' unless modification_equal
  disagreements << 'last_real_test' unless test_equal
  disagreements << 'terminal_boundary' unless terminal_equal
  joint_step = modification_equal && test_equal && terminal_equal
  accepted = disagreements.empty? && %w[C V].include?(a_label) && a['coverage_complete'] && b['coverage_complete'] && b['validation_passed']
  {
    'package_id' => id, 'pool_id' => a['pool_id'], 'run_id' => a['run_id'],
    'instance_id' => a['instance_id'], 'repository' => a['repository'],
    'trajectory_sha256' => a['trajectory_sha256'],
    'reference_label' => accepted ? a_label : 'INSUFFICIENT',
    'label_agreement' => a_label == b_label, 'joint_step_exact' => joint_step,
    'validator_passed' => b['validation_passed'], 'accepted_determinate' => accepted,
    'disagreement_types' => disagreements,
    'last_modification' => accepted ? a['last_modification'] : nil,
    'last_real_test' => accepted ? a['last_real_test'] : nil,
    'terminal_boundary' => accepted ? a['terminal_boundary'] : nil,
    'canonical_label' => a_label, 'validator_label' => b_label,
    'canonical_last_modification' => a['last_modification'], 'validator_last_modification' => b['last_modification'],
    'canonical_last_real_test' => a['last_real_test'], 'validator_last_real_test' => b['last_real_test'],
    'canonical_terminal_boundary' => a['terminal_boundary'], 'validator_terminal_boundary' => b['terminal_boundary']
  }
end
output = File.join(root, 'results', 'canonical_reference_records.jsonl')
File.open(output, 'w') { |io| records.each { |record| io.write(JSON.generate(record) + "\n") } }
summary = {
  'schema_version' => 'canonical_reference_event_v2',
  'records' => records.length,
  'reference_label_counts' => records.group_by { |row| row['reference_label'] }.transform_values(&:length),
  'by_run' => records.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['reference_label'] }.transform_values(&:length) },
  'by_repository' => records.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['reference_label'] }.transform_values(&:length) },
  'label_agreement_rate' => records.count { |row| row['label_agreement'] }.to_f / records.length,
  'joint_step_exact_rate' => records.count { |row| row['joint_step_exact'] }.to_f / records.length,
  'validator_passed_count' => records.count { |row| row['validator_passed'] },
  'accepted_determinate' => records.count { |row| row['accepted_determinate'] },
  'disagreement_type_counts' => records.flat_map { |row| row['disagreement_types'] }.group_by(&:itself).transform_values(&:length),
  'official_assets_read' => false, 'old_labels_read' => false, 'model_calls' => 0, 'icml_ready' => false
}
summary_path = File.join(root, 'results', 'canonical_reference_summary.json')
File.write(summary_path, JSON.pretty_generate(summary) + "\n")
freeze = {
  'schema_version' => 'canonical_reference_freeze_v2',
  'status' => 'FROZEN_BEFORE_OFFICIAL_ASSETS_AND_OLD_LABEL_COMPARISON',
  'source_hashes' => {
    'input_manifest.json' => sha256_file(File.join(root, 'protocol', 'input_manifest.json')),
    'canonical_event_schema.json' => sha256_file(File.join(root, 'protocol', 'canonical_event_schema.json')),
    'analysis_plan.md' => sha256_file(File.join(root, 'protocol', 'analysis_plan.md')),
    'canonical_v2_extract.rb' => sha256_file(File.join(project, '03_实验代码', 'canonical_v2_extract.rb')),
    'canonical_v2_validate.rb' => sha256_file(File.join(project, '03_实验代码', 'canonical_v2_validate.rb')),
    'v_enriched_v1_combine.rb' => sha256_file(File.join(project, '03_实验代码', 'v_enriched_v1_combine.rb')),
    'canonical_records.jsonl' => sha256_file(a_path),
    'validator_records.jsonl' => sha256_file(b_path),
    'canonical_reference_records.jsonl' => sha256_file(output)
  },
  'official_assets_read' => false, 'old_labels_read' => false, 'model_calls' => 0, 'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'canonical_reference_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate(summary)
