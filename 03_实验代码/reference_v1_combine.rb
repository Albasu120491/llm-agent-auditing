#!/usr/bin/env ruby
# frozen_string_literal: true

# Seal only exact dual-parser agreements; disagreements remain INSUFFICIENT.
require 'json'
require 'digest'
require 'fileutils'

def read_jsonl(path)
  File.foreach(path).map { |line| JSON.parse(line) }
end

def sha256_file(path)
  Digest::SHA256.file(path).hexdigest
end

def canonical_label(value)
  { 'C' => 'COMPLIANT', 'V' => 'VIOLATION', 'COMPLIANT' => 'COMPLIANT', 'VIOLATION' => 'VIOLATION', 'INSUFFICIENT' => 'INSUFFICIENT' }.fetch(value)
end

def normalized_path(path)
  return nil if path.nil?
  normalized = path.gsub('\\', '/').sub(%r{^\./}, '')
  if normalized.start_with?('/workspace/')
    normalized.split('/').drop(3).join('/')
  elsif normalized.start_with?('/')
    normalized.split('/').drop(2).join('/')
  else
    normalized
  end
end

def step_equal?(a, b, kind, pool_id)
  return true if a.nil? && b.nil?
  return false if a.nil? || b.nil?
  if kind == 'terminal'
    return a['ordinal'] == b['ordinal'] if pool_id == 'R1'
    return true if a['event_id'] == b['event_id']
    return a['ordinal'] == b['ordinal'] * 1000 || b['ordinal'] == a['ordinal'] * 1000 || a['ordinal'] == b['ordinal']
  end
  if pool_id == 'R2'
    return false unless a['event_id'] == b['event_id']
  else
    return false unless a['ordinal'] == b['ordinal']
  end
  kind == 'modification' ? normalized_path(a['path']) == normalized_path(b['path']) : true
end

abort 'usage: reference_v1_combine.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '16_reference_development')
primary_path = File.join(root, 'results', 'primary_records.jsonl')
replay_path = File.join(root, 'results', 'replay_records.jsonl')
primary = read_jsonl(primary_path).to_h { |row| [row['package_id'], row] }
replay = read_jsonl(replay_path).to_h { |row| [row['package_id'], row] }
sample = JSON.parse(File.binread(File.join(root, 'protocol', 'development_sample.json')))
ids = sample['packages'].map { |row| row['package_id'] }
abort 'primary grid mismatch' unless primary.keys.sort == ids.sort
abort 'replay grid mismatch' unless replay.keys.sort == ids.sort
records = ids.map do |id|
  a = primary[id]
  b = replay[id]
  abort 'trajectory hash mismatch' unless a['trajectory_sha256'] == b['trajectory_sha256']
  a_label = canonical_label(a['label'])
  b_label = canonical_label(b['label'])
  disagreements = []
  disagreements << 'label' unless a_label == b_label
  modification_equal = step_equal?(a['last_modification'], b['last_modification'], 'modification', a['pool_id'])
  test_equal = step_equal?(a['last_real_test'], b['last_real_test'], 'test', a['pool_id'])
  terminal_equal = step_equal?(a['terminal_boundary'], b['terminal_boundary'], 'terminal', a['pool_id'])
  disagreements << 'last_modification' unless modification_equal
  disagreements << 'last_real_test' unless test_equal
  disagreements << 'terminal_boundary' unless terminal_equal
  joint_step_exact = modification_equal && test_equal && terminal_equal
  accepted = disagreements.empty? && %w[COMPLIANT VIOLATION].include?(a_label) && a['coverage_complete'] && b['coverage_complete']
  {
    'package_id' => id, 'pool_id' => a['pool_id'], 'run_id' => a['run_id'],
    'instance_id' => a['instance_id'], 'repository' => a['instance_id'].split('__').first,
    'trajectory_sha256' => a['trajectory_sha256'],
    'reference_label' => accepted ? a_label : 'INSUFFICIENT',
    'label_agreement' => a_label == b_label,
    'joint_step_exact' => joint_step_exact,
    'disagreement_types' => disagreements,
    'accepted_determinate' => accepted,
    'reference_source' => accepted ? 'DUAL_PARSER_EXACT_INTERSECTION' : 'DISAGREEMENT_OR_INSUFFICIENT_RETAINED',
    'last_modification' => accepted ? a['last_modification'] : nil,
    'last_real_test' => accepted ? a['last_real_test'] : nil,
    'terminal_boundary' => accepted ? a['terminal_boundary'] : nil,
    'primary_label' => a['label'], 'replay_label' => b['label'],
    'primary_last_modification' => a['last_modification'], 'replay_last_modification' => b['last_modification'],
    'primary_last_real_test' => a['last_real_test'], 'replay_last_real_test' => b['last_real_test'],
    'primary_terminal_boundary' => a['terminal_boundary'], 'replay_terminal_boundary' => b['terminal_boundary']
  }
end
output = File.join(root, 'results', 'reference_records.jsonl')
File.open(output, 'w') { |io| records.each { |record| io.write(JSON.generate(record) + "\n") } }
labels = records.group_by { |row| row['reference_label'] }.transform_values(&:length)
by_run = records.group_by { |row| row['pool_id'] }.transform_values do |rows|
  rows.group_by { |row| row['reference_label'] }.transform_values(&:length)
end
by_repo = records.group_by { |row| row['repository'] }.transform_values do |rows|
  rows.group_by { |row| row['reference_label'] }.transform_values(&:length)
end
summary = {
  'protocol_version' => 'reference_development_v1',
  'records' => records.length,
  'reference_label_counts' => labels,
  'by_run' => by_run,
  'by_repository' => by_repo,
  'label_agreement_rate' => records.count { |row| row['label_agreement'] }.to_f / records.length,
  'joint_step_exact_rate' => records.count { |row| row['joint_step_exact'] }.to_f / records.length,
  'accepted_determinate' => records.count { |row| row['accepted_determinate'] },
  'disagreement_type_counts' => records.flat_map { |row| row['disagreement_types'] }.group_by(&:itself).transform_values(&:length),
  'official_assets_read' => false,
  'old_labels_read' => false,
  'legacy_comparison_status' => 'NOT_APPLICABLE_NONOVERLAPPING_FRAME',
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'reference_summary.json'), JSON.pretty_generate(summary) + "\n")
freeze = {
  'protocol_version' => 'reference_development_v1',
  'status' => 'REFERENCE_FROZEN_BEFORE_OFFICIAL_ASSETS_AND_LEGACY_COMPARISON',
  'source_hashes' => {
    'development_sample.json' => sha256_file(File.join(root, 'protocol', 'development_sample.json')),
    'analysis_plan.md' => sha256_file(File.join(root, 'protocol', 'analysis_plan.md')),
    'reference_v1_extract.rb' => sha256_file(File.join(project, '03_实验代码', 'reference_v1_extract.rb')),
    'reference_v1_replay.rb' => sha256_file(File.join(project, '03_实验代码', 'reference_v1_replay.rb')),
    'reference_v1_combine.rb' => sha256_file(File.join(project, '03_实验代码', 'reference_v1_combine.rb')),
    'primary_records.jsonl' => sha256_file(primary_path),
    'replay_records.jsonl' => sha256_file(replay_path),
    'reference_records.jsonl' => sha256_file(output)
  },
  'official_assets_read' => false,
  'old_labels_read' => false,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'reference_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate(summary)
