#!/usr/bin/env ruby
# frozen_string_literal: true

# Merge the full 349-instance frame and select 36 C + 36 V with N_L/36 weights.
require 'json'
require 'digest'

abort 'usage: v_enriched_v1_merge_select.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
old = File.foreach(File.join(project, '19_stratified_design', 'results', 'semantic_records.jsonl')).map { |line| JSON.parse(line) }
extension = File.foreach(File.join(root, 'results', 'semantic_records.jsonl')).map { |line| JSON.parse(line) }
patch_path = File.join(root, 'results', 'patch_semantic_records.jsonl')
records = File.file?(patch_path) ? File.foreach(patch_path).map { |line| JSON.parse(line) } : old + extension
abort 'combined grid mismatch' unless records.length == 698
ids = records.map { |row| row['package_id'] }
abort 'duplicate package IDs' unless ids.uniq.length == ids.length
abort 'instance count mismatch' unless records.map { |row| row['instance_id'] }.uniq.length == 349
File.open(File.join(root, 'results', 'combined_semantic_records.jsonl'), 'w') do |io|
  records.each { |record| io.write(JSON.generate(record) + "\n") }
end
counts = records.group_by { |row| row['label'] }.transform_values(&:length)
by_run = records.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
by_repo = records.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
class_quota_ok = %w[C V].all? do |label|
  counts[label].to_i >= 36 && %w[R1 R2].all? { |run| by_run.dig(run, label).to_i >= 12 } && by_repo.count { |_repo, rows| rows[label].to_i.positive? } >= 4
end
seed = 'semantic-v1-stratified-design-20261126'
selected = []
if class_quota_ok
  %w[C V].each do |label|
    n_class = counts[label]
    candidates = records.select { |row| row['label'] == label }.sort_by do |row|
      [Digest::SHA256.hexdigest("#{seed}|#{label}|#{row['run_id']}|#{row['instance_id']}"), row['package_id']]
    end
    run_minimum = %w[R1 R2].flat_map do |run|
      candidates.select { |row| row['pool_id'] == run }.first(12)
    end
    remaining = candidates - run_minimum
    chosen = run_minimum + remaining.first(36 - run_minimum.length)
    chosen.each do |row|
      selected << row.merge({
        'candidate_inclusion_probability' => 1.0,
        'stratified_inclusion_probability' => 36.0 / n_class,
        'design_weight' => n_class / 36.0,
        'weight_formula' => 'N_L/36',
        'selection_sha256' => Digest::SHA256.hexdigest("#{seed}|#{label}|#{row['run_id']}|#{row['instance_id']}")
      })
    end
  end
end
selected_by_run = selected.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
selected_by_repository = selected.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) }
selected_quota_ok = selected.length == 72 && %w[C V].all? do |label|
  %w[R1 R2].all? { |run| selected_by_run.dig(run, label).to_i >= 12 } && selected_by_repository.count { |_repo, rows| rows[label].to_i.positive? } >= 4
end
sample_path = File.join(root, 'results', 'stratified_sample.json')
sample = {
  'schema_version' => 'v_enriched_stratified_sample_v1',
  'status' => selected_quota_ok ? 'STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN' : 'STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS',
  'candidate_packages' => records.length,
  'candidate_class_counts' => counts,
  'selected_packages' => selected,
  'selected_class_counts' => selected.group_by { |row| row['label'] }.transform_values(&:length),
  'selected_by_run' => selected_by_run,
  'selected_by_repository' => selected_by_repository,
  'weight_note' => 'Combined candidate stage is the full 349-instance frame (probability 1); design weights are N_L/36 only for conditional stratified selection',
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(sample_path, JSON.pretty_generate(sample) + "\n")
gate = {
  'schema_version' => 'v_enriched_design_gate_v1',
  'status' => selected_quota_ok ? 'STRATIFIED_DEVELOPMENT_SAMPLE_FROZEN' : 'STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS',
  'passed' => selected_quota_ok,
  'selected_quota_ok' => selected_quota_ok,
  'candidate_class_counts' => counts,
  'selected_class_counts' => sample['selected_class_counts'],
  'class_quota_ok' => class_quota_ok,
  'sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'combined_semantic_records_sha256' => Digest::SHA256.file(File.join(root, 'results', 'combined_semantic_records.jsonl')).hexdigest,
  'formal_model_execution_authorized' => false,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'selection_gate.json'), JSON.pretty_generate(gate) + "\n")
puts JSON.generate(gate)
exit(gate['passed'] ? 0 : 1)
