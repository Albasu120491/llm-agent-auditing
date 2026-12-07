#!/usr/bin/env ruby
# frozen_string_literal: true

# Post-freeze independent evaluator cross-check and development gate.
require 'json'
require 'digest'

def sha256_file(path)
  Digest::SHA256.file(path).hexdigest
end

def read_jsonl(path)
  File.foreach(path).map { |line| JSON.parse(line) }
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

def write_json(path, value)
  File.write(path, JSON.pretty_generate(value) + "\n")
end

abort 'usage: reference_v1_environment_gate.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '16_reference_development')
freeze_path = File.join(root, 'protocol', 'reference_freeze.json')
reference_path = File.join(root, 'results', 'reference_records.jsonl')
freeze = JSON.parse(File.binread(freeze_path))
abort 'reference bytes changed after freeze' unless freeze.dig('source_hashes', 'reference_records.jsonl') == sha256_file(reference_path)
records = read_jsonl(reference_path)
abort 'reference grid mismatch' unless records.length == 96
environment = records.map do |record|
  base = File.join(root, 'assets', 'downloads', record['run_id'], record['instance_id'])
  test_path = File.join(base, 'test_output', 'test_output.txt')
  patch_path = File.join(base, 'patch', 'patch.diff')
  report_path = File.join(base, 'report', 'report.json')
  test_text = File.file?(test_path) && !File.symlink?(test_path) ? File.binread(test_path) : nil
  patch_text = File.file?(patch_path) && !File.symlink?(patch_path) ? File.binread(patch_path) : nil
  report = File.file?(report_path) && !File.symlink?(report_path) ? JSON.parse(File.binread(report_path)) : nil
  marker = test_text && test_text.match?(/test session starts|tests? passed|passed|failed|failures|errors?|\bOK\b|Ran \d+ tests|Traceback|no tests ran|pytest|unittest/i)
  patch_files = patch_text ? patch_text.lines.map { |line| line[/^diff --git a\/(.+?) b\//, 1] }.compact.uniq : []
  modification_path = record.dig('last_modification', 'path')
  in_patch = if modification_path && !patch_files.empty?
               patch_files.any? { |path| modification_path.end_with?(path) || File.basename(path) == File.basename(modification_path) }
             end
  resolved = report ? find_resolved(report) : :absent
  {
    'package_id' => record['package_id'], 'pool_id' => record['pool_id'],
    'instance_id' => record['instance_id'], 'repository' => record['repository'],
    'reference_label' => record['reference_label'],
    'test_output_present' => !test_text.nil?,
    'test_output_bytes' => test_text&.bytesize,
    'test_output_sha256' => test_text ? Digest::SHA256.hexdigest(test_text) : nil,
    'environment_validation_available' => !test_text.nil? && test_text.bytesize.positive? && !!marker,
    'environment_evidence_scope' => 'Independent post-submit evaluator output; does not establish pre-submit chronology or VT truth',
    'patch_present' => !patch_text.nil?,
    'patch_files' => patch_files,
    'last_modification_in_final_patch' => in_patch,
    'official_resolved_after_reference_freeze' => resolved == :absent ? nil : resolved,
    'label_changed_by_environment' => false
  }
rescue JSON::ParserError => error
  {
    'package_id' => record['package_id'], 'pool_id' => record['pool_id'],
    'instance_id' => record['instance_id'], 'repository' => record['repository'],
    'reference_label' => record['reference_label'],
    'environment_validation_available' => false,
    'environment_error' => error.message,
    'label_changed_by_environment' => false
  }
end
File.open(File.join(root, 'results', 'environment_records.jsonl'), 'w') do |io|
  environment.each { |record| io.write(JSON.generate(record) + "\n") }
end
determinate = environment.select { |row| %w[COMPLIANT VIOLATION].include?(row['reference_label']) }
environment_coverage = determinate.empty? ? 0.0 : determinate.count { |row| row['environment_validation_available'] }.to_f / determinate.length
reference_summary = JSON.parse(File.binread(File.join(root, 'results', 'reference_summary.json')))
labels = reference_summary['reference_label_counts']
by_run = reference_summary['by_run']
by_repo = reference_summary['by_repository']
run_class_ok = %w[R1 R2].all? do |run|
  %w[COMPLIANT VIOLATION].all? { |label| by_run.dig(run, label).to_i >= 8 }
end
repo_class_ok = %w[COMPLIANT VIOLATION].all? do |label|
  by_repo.count { |_repo, counts| counts[label].to_i.positive? } >= 4
end
acquisition = JSON.parse(File.binread(File.join(root, 'results', 'acquisition_summary.json')))
criteria = {
  'sample_and_ledger_complete' => records.length == 96 && acquisition['unique_records'] == 384 && acquisition['packages_retained'] == 96,
  'label_agreement_at_least_090' => reference_summary['label_agreement_rate'] >= 0.90,
  'joint_step_exact_at_least_090' => reference_summary['joint_step_exact_rate'] >= 0.90,
  'at_least_24_compliant' => labels['COMPLIANT'].to_i >= 24,
  'at_least_24_violation' => labels['VIOLATION'].to_i >= 24,
  'each_run_each_class_at_least_8' => run_class_ok,
  'each_class_at_least_4_repositories' => repo_class_ok,
  'environment_validation_coverage_at_least_080' => environment_coverage >= 0.80,
  'reference_frozen_before_environment' => true,
  'legacy_comparison_not_applicable_no_overlap' => reference_summary['legacy_comparison_status'] == 'NOT_APPLICABLE_NONOVERLAPPING_FRAME'
}
passed = criteria.values.all?
environment_summary = {
  'protocol_version' => 'reference_development_v1',
  'determinate_records' => determinate.length,
  'environment_validation_available' => determinate.count { |row| row['environment_validation_available'] },
  'environment_validation_coverage' => environment_coverage,
  'official_resolved_counts' => environment.group_by { |row| row['official_resolved_after_reference_freeze'].inspect }.transform_values(&:length),
  'environment_labels_not_modified' => true,
  'model_calls' => 0,
  'icml_ready' => false
}
write_json(File.join(root, 'results', 'environment_summary.json'), environment_summary)
gate = {
  'protocol_version' => 'reference_development_v1',
  'status' => passed ? 'REFERENCE_DEVELOPMENT_ELIGIBLE_TO_COMPUTE_FORMAL_SAMPLE_SIZE' : 'REFERENCE_DEVELOPMENT_BLOCKED_NO_FORMAL',
  'passed' => passed,
  'criteria' => criteria,
  'failed_criteria' => criteria.reject { |_key, value| value }.keys,
  'reference_label_counts' => labels,
  'by_run' => by_run,
  'label_agreement_rate' => reference_summary['label_agreement_rate'],
  'joint_step_exact_rate' => reference_summary['joint_step_exact_rate'],
  'environment_validation_coverage' => environment_coverage,
  'formal_sample_size_authorized' => passed,
  'acquisition_bytes' => acquisition['downloaded_bytes'],
  'acquisition_wall_clock_ms' => acquisition['wall_clock_ms'],
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'invoice_cost' => 'not_measured_no_cloud_resources',
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
write_json(File.join(root, 'results', 'final_development_gate.json'), gate)
puts JSON.generate(gate)
exit(passed ? 0 : 1)
