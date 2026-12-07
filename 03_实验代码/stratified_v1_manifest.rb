#!/usr/bin/env ruby
# frozen_string_literal: true

# Complete stratified-design delivery manifest and secret scan.
require 'json'
require 'digest'
require 'find'

abort 'usage: stratified_v1_manifest.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '19_stratified_design')
code = File.join(project, '03_实验代码')
manifest_path = File.join(root, 'stratified_file_manifest.jsonl')
summary_path = File.join(root, 'reproducibility_manifest.json')
files = []
symlinks = []
secret_findings = []
secret_rules = {
  'private_key_block' => /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/,
  'aws_access_key' => /\bAKIA[0-9A-Z]{16}\b/,
  'openai_style_key' => /\bsk-[A-Za-z0-9_-]{20,}\b/,
  'bearer_token' => /Bearer\s+[A-Za-z0-9_.-]{20,}/,
  'literal_api_key_assignment' => /(?:api_key|vllm_api_key|runpod_api_key)\s*[:=]\s*["'][A-Za-z0-9_-]{16,}["']/i
}
[['19_stratified_design', root], ['03_实验代码', code]].each do |prefix, base|
  Find.find(base) do |path|
    relative = path == base ? prefix : "#{prefix}/#{path.delete_prefix(base + '/')}"
    next if prefix == '03_实验代码' && File.basename(path) !~ /^(?:stratified_v1|semantic_v1|canonical_v2).*\.rb$/
    if File.symlink?(path)
      symlinks << relative
      Find.prune
      next
    end
    if File.directory?(path)
      Find.prune if path.split(File::SEPARATOR).include?('__pycache__')
      next
    end
    next unless File.file?(path)
    next if [manifest_path, summary_path].include?(path)
    digest = Digest::SHA256.file(path).hexdigest
    size = File.size(path)
    files << { 'path' => relative, 'bytes' => size, 'sha256' => digest }
    next if size > 20_000_000
    text = File.binread(path).force_encoding('UTF-8')
    next unless text.valid_encoding?
    secret_rules.each do |rule, pattern|
      secret_findings << { 'path' => relative, 'rule' => rule } if text.match?(pattern)
    end
  end
end
files.sort_by! { |row| row['path'] }
secret_findings.sort_by! { |row| [row['path'], row['rule']] }
File.open(manifest_path, 'w') { |io| files.each { |row| io.write(JSON.generate(row) + "\n") } }
gate_path = File.join(root, 'results', 'selection_gate.json')
gate = JSON.parse(File.binread(gate_path))
semantic_summary = JSON.parse(File.binread(File.join(root, 'results', 'semantic_summary.json')))
sample = JSON.parse(File.binread(File.join(root, 'results', 'stratified_sample.json')))
required = %w[
  protocol/analysis_plan.md protocol/candidate_pool.json protocol/acquisition_plan.json protocol/design_freeze.json
  protocol/input_manifest.json protocol/canonical_reference_freeze.json results/acquisition_summary.json
  results/canonical_summary.json results/validator_summary.json results/canonical_reference_summary.json
  results/semantic_summary.json results/selection_gate.json results/stratified_sample.json
  results/transition_review.json results/transition_fix_confirmation.json results/semantic_test_verification.json
  decision_report.md negative_results.md consistency_review.md
]
missing = required.reject { |relative| File.file?(File.join(root, relative)) }
semantic_gate18_path = File.join(project, '18_semantic_adjudication', 'results', 'semantic_gate.json')
summary = {
  'schema_version' => 'stratified_design_reproducibility_v1',
  'file_manifest' => '19_stratified_design/stratified_file_manifest.jsonl',
  'file_count' => files.length,
  'total_bytes' => files.sum { |row| row['bytes'] },
  'file_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'missing_required_files' => missing,
  'symlink_count' => symlinks.length,
  'symlinks' => symlinks,
  'secret_finding_count' => secret_findings.length,
  'secret_findings' => secret_findings,
  'gate_status' => gate['status'],
  'experimental_gate_passed' => gate['passed'],
  'selected_packages' => sample['selected_packages'].length,
  'candidate_label_counts' => semantic_summary['label_counts'],
  'remaining_semantic_errors' => semantic_summary['remaining_semantic_errors'],
  'formal_model_execution_authorized' => false,
  'gate_sha256' => Digest::SHA256.file(gate_path).hexdigest,
  'semantic_records_sha256' => gate['semantic_records_sha256'],
  'semantic_gate18_sha256' => Digest::SHA256.file(semantic_gate18_path).hexdigest,
  'transition_review_sha256' => Digest::SHA256.file(File.join(root, 'results', 'transition_review.json')).hexdigest,
  'transition_fix_confirmation_sha256' => Digest::SHA256.file(File.join(root, 'results', 'transition_fix_confirmation.json')).hexdigest,
  'decision_report_sha256' => Digest::SHA256.file(File.join(root, 'decision_report.md')).hexdigest,
  'failed_versions_preserved' => Dir[File.join(root, 'results', '*pre*'), File.join(root, 'results', '*provisional*'), File.join(root, 'results', '*interface*')].map { |path| path.delete_prefix(project + '/') }.sort,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'invoice_cost' => 'not_measured_no_cloud_resources',
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
summary['delivery_passed'] = secret_findings.empty? && symlinks.empty? && missing.empty? && gate['status'] == 'STRATIFIED_DESIGN_BLOCKED_INSUFFICIENT_CLASS' && sample['selected_packages'].empty? && semantic_summary['remaining_semantic_errors'] == 0
File.write(summary_path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ delivery_passed: summary['delivery_passed'], files: files.length, secret_findings: secret_findings.length, symlinks: symlinks.length, gate_status: gate['status'], selected_packages: sample['selected_packages'].length, icml_ready: false })
exit(summary['delivery_passed'] ? 0 : 1)
