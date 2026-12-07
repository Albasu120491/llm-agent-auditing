#!/usr/bin/env ruby
# frozen_string_literal: true

# Select 36 C + 36 V with frozen two-stage inclusion probabilities and weights.
require 'json'
require 'digest'

abort 'usage: stratified_v1_select.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '19_stratified_design')
semantic_path = File.join(root, 'results', 'semantic_records.jsonl')
records = File.foreach(semantic_path).map { |line| JSON.parse(line) }
seed = 'semantic-v1-stratified-design-20261126'
counts = records.group_by { |row| row['label'] }.transform_values(&:length)
by_run = records.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
by_repo = records.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
class_quota_ok = %w[C V].all? do |label|
  counts[label].to_i >= 36 && %w[R1 R2].all? { |run| by_run.dig(run, label).to_i >= 12 } && by_repo.count { |_repo, rows| rows[label].to_i.positive? } >= 4
end
semantic_summary = JSON.parse(File.binread(File.join(root, 'results', 'semantic_summary.json')))
selected = []
if class_quota_ok && semantic_summary['sample_design_authorized']
  %w[C V].each do |label|
    candidates = records.select { |row| row['label'] == label }.sort_by do |row|
      [Digest::SHA256.hexdigest("#{seed}|#{label}|#{row['run_id']}|#{row['instance_id']}"), row['package_id']]
    end.first(36)
    n_class = counts[label]
    candidates.each do |row|
      p1 = 192.0 / 349.0
      p2 = 36.0 / n_class
      probability = p1 * p2
      selected << row.merge({
        'inclusion_probability' => {
          'candidate_stage' => '192/349', 'stratified_stage' => "36/#{n_class}",
          'combined_decimal' => probability
        },
        'design_weight' => (349.0 / 192.0) * (n_class / 36.0),
        'weight_formula' => '(349/192)*(N_L/36)',
        'selection_sha256' => Digest::SHA256.hexdigest("#{seed}|#{label}|#{row['run_id']}|#{row['instance_id']}")
      })
    end
  end
end
sample_path = File.join(root, 'results', 'stratified_sample.json')
sample = {
  'schema_version' => 'stratified_development_sample_v1',
  'status' => selected.length == 72 ? 'STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN' : 'STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS',
  'candidate_packages' => records.length,
  'candidate_class_counts' => counts,
  'selected_packages' => selected,
  'selected_class_counts' => selected.group_by { |row| row['label'] }.transform_values(&:length),
  'selected_by_run' => selected.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'selected_by_repository' => selected.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'weight_note' => 'Design weights correct only the frozen two-stage inclusion probabilities; they do not correct nonresponse, label error, frame coverage, or production distribution',
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(sample_path, JSON.pretty_generate(sample) + "\n")
gate = {
  'schema_version' => 'stratified_design_gate_v1',
  'status' => selected.length == 72 ? 'STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN' : 'STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS',
  'passed' => selected.length == 72,
  'candidate_class_counts' => counts,
  'selected_class_counts' => sample['selected_class_counts'],
  'class_quota_ok' => class_quota_ok,
  'semantic_role_coverage' => semantic_summary['semantic_role_coverage'],
  'remaining_semantic_errors' => semantic_summary['remaining_semantic_errors'],
  'sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'semantic_records_sha256' => Digest::SHA256.file(semantic_path).hexdigest,
  'formal_model_execution_authorized' => false,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'selection_gate.json'), JSON.pretty_generate(gate) + "\n")
puts JSON.generate(gate)
exit(gate['passed'] ? 0 : 1)
