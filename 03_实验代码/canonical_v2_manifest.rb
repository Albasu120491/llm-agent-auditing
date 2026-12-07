#!/usr/bin/env ruby
# frozen_string_literal: true

# Complete canonical-reference delivery manifest and secret scan.
require 'json'
require 'digest'
require 'find'

abort 'usage: canonical_v2_manifest.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '17_canonical_reference')
code = File.join(project, '03_实验代码')
manifest_path = File.join(root, 'canonical_file_manifest.jsonl')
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
[['17_canonical_reference', root], ['03_实验代码', code]].each do |prefix, base|
  Find.find(base) do |path|
    relative = path == base ? prefix : "#{prefix}/#{path.delete_prefix(base + '/')}"
    next if prefix == '03_实验代码' && File.basename(path) !~ /^canonical_v2_.*\.rb$/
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
gate_path = File.join(root, 'results', 'final_canonical_gate.json')
gate = JSON.parse(File.binread(gate_path))
required = %w[
  protocol/analysis_plan.md protocol/canonical_event_schema.json protocol/input_manifest.json
  protocol/input_freeze.json protocol/canonical_reference_freeze.json
  results/canonical_summary.json results/validator_summary.json results/canonical_reference_summary.json
  results/canonical_environment_summary.json results/final_canonical_gate.json
  results/canonical_test_verification.json results/validator_test_verification.json
  decision_report.md negative_results.md consistency_review.md
]
missing = required.reject { |relative| File.file?(File.join(root, relative)) }
summary = {
  'schema_version' => 'canonical_reference_reproducibility_v2',
  'file_manifest' => '17_canonical_reference/canonical_file_manifest.jsonl',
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
  'formal_sample_size_authorized' => gate['formal_sample_size_authorized'],
  'gate_sha256' => Digest::SHA256.file(gate_path).hexdigest,
  'reference_freeze_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'canonical_reference_freeze.json')).hexdigest,
  'decision_report_sha256' => Digest::SHA256.file(File.join(root, 'decision_report.md')).hexdigest,
  'input_manifest_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'input_manifest.json')).hexdigest,
  'failed_and_provisional_versions_preserved' => Dir[File.join(root, 'results', '*v1*'), File.join(root, 'results', '*v3*'), File.join(root, 'results', '*provisional*'), File.join(root, 'results', '*interface*')].map { |path| path.delete_prefix(project + '/') }.sort,
  'official_assets_read_only_after_reference_freeze' => true,
  'old_labels_read_only_after_reference_freeze' => true,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'invoice_cost' => 'not_measured_no_cloud_resources',
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
summary['delivery_passed'] = secret_findings.empty? && symlinks.empty? && missing.empty? && gate['status'] == 'CANONICAL_REFERENCE_BLOCKED_NO_FORMAL' && gate['formal_sample_size_authorized'] == false
File.write(summary_path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ delivery_passed: summary['delivery_passed'], files: files.length, secret_findings: secret_findings.length, symlinks: symlinks.length, gate_status: gate['status'], icml_ready: false })
exit(summary['delivery_passed'] ? 0 : 1)
