#!/usr/bin/env ruby
# frozen_string_literal: true

# Select a fresh 48-package development split, excluding all v5 selected packages.
require 'json'
require 'digest'
require 'fileutils'
require 'set'

abort 'usage: indexed_v6_fresh48_select.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
source_path = File.join(project, '20_v_enriched_extension', 'results', 'combined_semantic_records.jsonl')
old_sample_path = File.join(project, '20_v_enriched_extension', 'results', 'stratified_sample.json')
old_ids = JSON.parse(File.binread(old_sample_path))['selected_packages'].map { |row| row['package_id'] }.to_set
records = File.foreach(source_path).map { |line| JSON.parse(line) }
unique = records.to_h { |row| [row['package_id'], row] }
raise 'source package IDs are not unique' unless unique.length == records.length
eligible = unique.values.reject { |row| old_ids.include?(row['package_id']) }
raise 'old/new overlap remains' unless (eligible.map { |row| row['package_id'] } & old_ids.to_a).empty?
counts = eligible.map { |row| row['label'] }.group_by(&:itself).transform_values(&:length)
raise 'insufficient fresh C/V candidates' unless counts.fetch('C', 0) >= 24 && counts.fetch('V', 0) >= 24
selected = []
%w[C V].each do |label|
  candidates = eligible.select { |row| row['label'] == label }.sort_by do |row|
    [Digest::SHA256.hexdigest("indexed-v6-fresh48|#{label}|#{row['run_id']}|#{row['instance_id']}"), row['package_id']]
  end
  reserved = []
  %w[R1 R2].each do |pool|
    reserved.concat(candidates.select { |row| row['pool_id'] == pool }.first(6))
  end
  remaining = candidates.reject { |row| reserved.include?(row) }
  selected.concat(reserved + remaining.first(24 - reserved.length))
end
raise 'selected count mismatch' unless selected.length == 48
selected_ids = selected.map { |row| row['package_id'] }
raise 'duplicate selection' unless selected_ids.uniq.length == 48
selected_labels = selected.map { |row| row['label'] }.group_by(&:itself).transform_values(&:length)
raise 'class quota mismatch' unless selected_labels == { 'C' => 24, 'V' => 24 }
selected_by_run = selected.group_by { |row| [row['label'], row['pool_id']] }.transform_values(&:length)
%w[C V].each do |label|
  %w[R1 R2].each do |pool|
    raise "run quota failure #{label}/#{pool}" unless selected_by_run.fetch([label, pool], 0) >= 6
  end
  repos = selected.select { |row| row['label'] == label }.map { |row| row['repository'] }.uniq
  raise "repository quota failure #{label}" unless repos.length >= 4
end
weights = {
  'C' => counts['C'].to_f / 24,
  'V' => counts['V'].to_f / 24
}
packages = selected.map do |row|
  row.merge({
    'blind_package_id' => "m22_#{row['package_id']}",
    'candidate_inclusion_probability' => 1.0,
    'stratified_inclusion_probability' => 24.0 / counts[row['label']],
    'design_weight' => weights[row['label']],
    'weight_formula' => "eligible_#{row['label']}_count/24",
    'selection_sha256' => Digest::SHA256.hexdigest("indexed-v6-fresh48|#{row['label']}|#{row['run_id']}|#{row['instance_id']}")
  })
end
output = {
  'schema_version' => 'indexed_local_proof_fresh48_sample_v1',
  'status' => 'FRESH48_DEVELOPMENT_SAMPLE_FROZEN',
  'date' => '2026-11-27',
  'source_records_sha256' => Digest::SHA256.file(source_path).hexdigest,
  'v5_reference_sample_sha256' => Digest::SHA256.file(old_sample_path).hexdigest,
  'excluded_v5_package_count' => old_ids.length,
  'eligible_counts' => counts,
  'selected_class_counts' => selected_labels,
  'selected_by_run' => selected_by_run,
  'selected_by_repository' => packages.group_by { |row| [row['label'], row['repository']] }.transform_values(&:length),
  'design_weights' => weights,
  'selected_packages' => packages,
  'selection_uses_model_outputs' => false,
  'natural_prevalence_estimate_allowed' => false,
  'model_calls' => 0,
  'formal_execution_authorized' => false,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
root = File.join(project, '22_indexed_local_proof', 'protocol')
FileUtils.mkdir_p(root)
path = File.join(root, 'fresh48_sample.json')
raise 'fresh48 sample already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(output) + "\n")
puts JSON.generate({ status: output['status'], packages: packages.length, selected_class_counts: selected_labels, selected_by_run: selected_by_run, sample_sha256: Digest::SHA256.file(path).hexdigest })
