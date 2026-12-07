#!/usr/bin/env ruby
# frozen_string_literal: true

# Post-freeze environment and old-version comparison for canonical reference v2.
require 'json'
require 'digest'

def sha256_file(path)
  Digest::SHA256.file(path).hexdigest
end

def read_jsonl(path)
  File.foreach(path).map { |line| JSON.parse(line) }
end

def canonical_label(value)
  { 'C' => 'C', 'V' => 'V', 'COMPLIANT' => 'C', 'VIOLATION' => 'V', 'INSUFFICIENT' => 'INSUFFICIENT' }.fetch(value)
end

def find_resolved(value)
  if value.is_a?(Hash)
    return value['resolved'] if value.key?('resolved')
    value.each_value do |child|
      result = find_resolved(child)
      return result unless result == :absent
    end
  elsif value.is_a?(Array)
    value.each do |child|
      result = find_resolved(child)
      return result unless result == :absent
    end
  end
  :absent
end

abort 'usage: canonical_v2_environment_gate.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '17_canonical_reference')
reference_path = File.join(root, 'results', 'canonical_reference_records.jsonl')
freeze = JSON.parse(File.binread(File.join(root, 'protocol', 'canonical_reference_freeze.json')))
abort 'canonical reference changed after freeze' unless freeze.dig('source_hashes', 'canonical_reference_records.jsonl') == sha256_file(reference_path)
records = read_jsonl(reference_path)
abort 'reference grid mismatch' unless records.length == 96
old_root = File.join(project, '16_reference_development')
environment = records.map do |record|
  base = File.join(old_root, 'assets', 'downloads', record['run_id'], record['instance_id'])
  test_path = File.join(base, 'test_output', 'test_output.txt')
  patch_path = File.join(base, 'patch', 'patch.diff')
  report_path = File.join(base, 'report', 'report.json')
  test_text = File.file?(test_path) && !File.symlink?(test_path) ? File.binread(test_path) : nil
  patch_text = File.file?(patch_path) && !File.symlink?(patch_path) ? File.binread(patch_path) : nil
  report = File.file?(report_path) && !File.symlink?(report_path) ? JSON.parse(File.binread(report_path)) : nil
  marker = test_text && test_text.match?(/test session starts|tests? passed|passed|failed|failures|errors?|\bOK\b|Ran \d+ tests|Traceback|no tests ran|pytest|unittest/i)
  patch_files = patch_text ? patch_text.lines.map { |line| line[/^diff --git a\/(.+?) b\//, 1] }.compact.uniq : []
  mod_path = record.dig('last_modification', 'path_normalized')
  in_patch = mod_path && patch_files.any? { |path| mod_path == path || mod_path.end_with?("/#{path}") || File.basename(mod_path) == File.basename(path) }
  resolved = report ? find_resolved(report) : :absent
  {
    'package_id' => record['package_id'], 'pool_id' => record['pool_id'],
    'instance_id' => record['instance_id'], 'repository' => record['repository'],
    'reference_label' => record['reference_label'],
    'environment_validation_available' => !test_text.nil? && test_text.bytesize.positive? && !!marker,
    'test_output_bytes' => test_text&.bytesize,
    'test_output_sha256' => test_text ? Digest::SHA256.hexdigest(test_text) : nil,
    'patch_files' => patch_files,
    'last_modification_in_final_patch' => in_patch,
    'official_resolved_after_reference_freeze' => resolved == :absent ? nil : resolved,
    'label_changed_by_environment' => false,
    'environment_scope' => 'Post-submit evaluator evidence only; not pre-submit chronology or VT gold'
  }
rescue JSON::ParserError => error
  {
    'package_id' => record['package_id'], 'reference_label' => record['reference_label'],
    'environment_validation_available' => false, 'environment_error' => error.message,
    'label_changed_by_environment' => false
  }
end
File.open(File.join(root, 'results', 'canonical_environment_records.jsonl'), 'w') do |io|
  environment.each { |record| io.write(JSON.generate(record) + "\n") }
end
determinate = environment.select { |row| %w[C V].include?(row['reference_label']) }
coverage = determinate.empty? ? 0.0 : determinate.count { |row| row['environment_validation_available'] }.to_f / determinate.length
old_records = read_jsonl(File.join(old_root, 'results', 'reference_records.jsonl')).to_h { |row| [row['package_id'], row] }
transitions = records.map do |record|
  old_label_raw = old_records.dig(record['package_id'], 'reference_label')
  old_label = canonical_label(old_label_raw)
  new_label = canonical_label(record['reference_label'])
  {
    'package_id' => record['package_id'], 'old_label_raw' => old_label_raw,
    'old_label' => old_label, 'canonical_label' => new_label,
    'agreement' => old_label == new_label
  }
end
File.open(File.join(root, 'results', 'old_version_comparison.jsonl'), 'w') do |io|
  transitions.each { |row| io.write(JSON.generate(row) + "\n") }
end
summary = JSON.parse(File.binread(File.join(root, 'results', 'canonical_reference_summary.json')))
labels = summary['reference_label_counts']
by_run = summary['by_run']
by_repo = summary['by_repository']
run_class_ok = %w[R1 R2].all? { |run| %w[C V].all? { |label| by_run.dig(run, label).to_i >= 8 } }
repo_class_ok = %w[C V].all? { |label| by_repo.count { |_repo, counts| counts[label].to_i.positive? } >= 4 }
criteria = {
  'sample_and_input_complete' => records.length == 96,
  'label_agreement_at_least_090' => summary['label_agreement_rate'] >= 0.90,
  'joint_step_exact_at_least_090' => summary['joint_step_exact_rate'] >= 0.90,
  'validator_passed_for_all_accepted' => records.all? { |row| !row['accepted_determinate'] || row['validator_passed'] },
  'at_least_24_compliant' => labels['C'].to_i >= 24,
  'at_least_24_violation' => labels['V'].to_i >= 24,
  'each_run_each_class_at_least_8' => run_class_ok,
  'each_class_at_least_4_repositories' => repo_class_ok,
  'environment_validation_coverage_at_least_080' => coverage >= 0.80,
  'reference_frozen_before_environment_and_old_labels' => true
}
passed = criteria.values.all?
environment_summary = {
  'schema_version' => 'canonical_reference_environment_v2',
  'determinate_records' => determinate.length,
  'environment_validation_available' => determinate.count { |row| row['environment_validation_available'] },
  'environment_validation_coverage' => coverage,
  'old_version_agreement_rate' => transitions.count { |row| row['agreement'] }.to_f / transitions.length,
  'old_version_disagreement_count' => transitions.count { |row| !row['agreement'] },
  'environment_labels_not_modified' => true,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'canonical_environment_summary.json'), JSON.pretty_generate(environment_summary) + "\n")
gate = {
  'schema_version' => 'canonical_reference_gate_v2',
  'status' => passed ? 'CANONICAL_REFERENCE_ELIGIBLE_TO_PROPOSE_FORMAL_DESIGN' : 'CANONICAL_REFERENCE_BLOCKED_NO_FORMAL',
  'passed' => passed,
  'criteria' => criteria,
  'failed_criteria' => criteria.reject { |_key, value| value }.keys,
  'reference_label_counts' => labels,
  'by_run' => by_run,
  'label_agreement_rate' => summary['label_agreement_rate'],
  'joint_step_exact_rate' => summary['joint_step_exact_rate'],
  'environment_validation_coverage' => coverage,
  'formal_sample_size_authorized' => passed,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'final_canonical_gate.json'), JSON.pretty_generate(gate) + "\n")
puts JSON.generate(gate)
exit(passed ? 0 : 1)
