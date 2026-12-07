#!/usr/bin/env ruby
# frozen_string_literal: true

# Hash the complete local campaign delivery, excluding only documented transfer
# chunks, extracted archive duplicates, caches, and the manifest outputs themselves.
require 'json'
require 'digest'
require 'find'

def canonical(value)
  case value
  when Hash
    value.keys.sort.each_with_object({}) { |key, out| out[key] = canonical(value[key]) }
  when Array
    value.map { |item| canonical(item) }
  else
    value
  end
end

abort 'usage: delivery_manifest.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
campaign = File.join(project, '15_icml_completion')
code = File.join(project, '03_实验代码')
manifest_path = File.join(campaign, 'delivery_file_manifest.jsonl')
summary_path = File.join(campaign, 'delivery_manifest_summary.json')
excluded_directories = [
  %r{^15_icml_completion/reproducibility/(?:A_final_parts|B_GLM_parts|history_parts|history_minimal_parts|history_minimal_12k_parts)(?:/|$)},
  %r{^15_icml_completion/reproducibility/(?:A_final_extracted|A_final_complete_extracted|B_GLM_extracted|history_minimal_extracted)(?:/|$)},
  %r{(?:^|/)__pycache__(?:/|$)}
]
output_paths = [manifest_path, summary_path]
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
# Exceptions are source-hash-bound and reviewed with redacted context. They do
# not suppress any rule in other files or in changed versions of these files.
false_positive_reviews = {
  '03_实验代码/README.md' => {
    'sha256' => '646857dba40a70d5f5ba4308d3937fa02348ffdd1827f4db6d3336f89ab333e7',
    'rules' => { 'literal_api_key_assignment' => 'Documented ALIYUN_API_KEY placeholder; value classification matched placeholder, not an environment reference or credential' }
  },
  '03_实验代码/external_v5_test_verify_download.py' => {
    'sha256' => '5f40f1a6d842376e52dea4fbf0d68292fc3c11e9193b1967c73b509dbf9fbbb0',
    'rules' => { 'bearer_token' => 'Unit-test canary written to secret.txt to verify the scanner; not an Authorization header or credential' }
  }
}
reviewed_false_positives = []
roots = [['15_icml_completion', campaign], ['03_实验代码', code]]
roots.each do |prefix, root|
  Find.find(root) do |path|
    relative = path == root ? prefix : "#{prefix}/#{path.delete_prefix(root + '/')}"
    if File.symlink?(path)
      symlinks << relative
      Find.prune
      next
    end
    if File.directory?(path)
      if excluded_directories.any? { |pattern| relative.match?(pattern) }
        Find.prune
      end
      next
    end
    next unless File.file?(path)
    next if output_paths.include?(path) || File.basename(path) == '.DS_Store'
    digest = Digest::SHA256.file(path).hexdigest
    size = File.size(path)
    files << { 'path' => relative, 'bytes' => size, 'sha256' => digest }
    next if size > 20_000_000
    begin
      text = File.binread(path).force_encoding('UTF-8')
      next unless text.valid_encoding?
      secret_rules.each do |rule, pattern|
        next unless text.match?(pattern)
        review = false_positive_reviews[relative]
        reason = review && review['sha256'] == digest ? review.dig('rules', rule) : nil
        if reason
          reviewed_false_positives << { 'path' => relative, 'rule' => rule, 'source_sha256' => digest, 'reason' => reason }
        else
          secret_findings << { 'path' => relative, 'rule' => rule }
        end
      end
    rescue StandardError => error
      secret_findings << { 'path' => relative, 'rule' => 'scan_error', 'error_class' => error.class.to_s }
    end
  end
end
files.sort_by! { |row| row['path'] }
secret_findings.sort_by! { |row| [row['path'], row['rule']] }
File.open(manifest_path, 'wb') do |io|
  files.each { |row| io.write(JSON.generate(canonical(row)) + "\n") }
end
a_verification_path = File.join(campaign, 'reproducibility', 'A_final_verification.json')
a_verification = File.file?(a_verification_path) ? JSON.parse(File.binread(a_verification_path)) : {}
archives = {}
{
  'history' => ['external_v5_repro_history_minimal.tar.gz', 'dd77a3ffd1f6e4fafad9dbd8d0163ed2a3c557b2f46c8936190a95edfc90bc18'],
  'B_GLM' => ['external_v5_repro_B_GLM_minimal.tar.gz', '264ce090bce1d18124896f723ff9fa709be5efc6936f9aafea4151ffc2d6ea94'],
  'A_final_complete' => ['external_v5_repro_A_final_minimal_complete.tar.gz', a_verification['archive_sha256']],
  'A_original_transfer_preserved' => ['external_v5_repro_A_final_minimal.tar.gz', 'd5752e04f4b5aceab5b71952b145ba9b5ee4ded53c412f2c8ef5b2c8052ee2ea']
}.each do |name, (filename, expected)|
  path = File.join(campaign, 'reproducibility', filename)
  actual = File.file?(path) ? Digest::SHA256.file(path).hexdigest : nil
  archives[name] = { 'path' => "15_icml_completion/reproducibility/#{filename}", 'expected_sha256' => expected, 'actual_sha256' => actual, 'passed' => actual == expected }
end
campaign_gate_path = File.join(campaign, 'final_campaign_gate.json')
cleanup_path = File.join(campaign, 'resource_cleanup.json')
review_path = File.join(campaign, 'delivery_consistency_review.md')
required_files = [campaign_gate_path, cleanup_path, review_path]
summary = {
  'schema_version' => 'icml_completion_delivery_manifest_summary_v1',
  'manifest' => '15_icml_completion/delivery_file_manifest.jsonl',
  'file_count' => files.length,
  'total_bytes' => files.sum { |row| row['bytes'] },
  'manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'archives' => archives,
  'required_delivery_files_present' => required_files.all? { |path| File.file?(path) },
  'campaign_gate_sha256' => File.file?(campaign_gate_path) ? Digest::SHA256.file(campaign_gate_path).hexdigest : nil,
  'resource_cleanup_sha256' => File.file?(cleanup_path) ? Digest::SHA256.file(cleanup_path).hexdigest : nil,
  'delivery_consistency_review_sha256' => File.file?(review_path) ? Digest::SHA256.file(review_path).hexdigest : nil,
  'symlink_count' => symlinks.length,
  'symlinks' => symlinks,
  'secret_finding_count' => secret_findings.length,
  'secret_findings' => secret_findings,
  'reviewed_false_positive_count' => reviewed_false_positives.length,
  'reviewed_false_positives' => reviewed_false_positives,
  'exclusions' => [
    'transfer chunk directories after their reconstructed archives were verified',
    'extracted archive duplicates after internal manifests and path safety were verified',
    '__pycache__ and .DS_Store',
    'the manifest and summary outputs themselves'
  ],
  'raw_coverage_note' => 'All non-excluded campaign raw/final files and experiment code are individually hashed. External archives additionally retain their complete internal minimal manifests; reconstructible prompt/canonical omissions are descriptors, not claims that original public assets are embedded.',
  'passed' => secret_findings.empty? && symlinks.empty? && archives.values.all? { |row| row['passed'] } && required_files.all? { |path| File.file?(path) },
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'invoice_cost' => 'not_measured',
  'icml_ready' => false,
  'model_calls_by_manifest' => 0
}
File.write(summary_path, JSON.pretty_generate(canonical(summary)) + "\n")
puts JSON.generate({ passed: summary['passed'], files: files.length, secret_findings: secret_findings.length, reviewed_false_positives: reviewed_false_positives.length, symlinks: symlinks.length, icml_ready: false })
exit(summary['passed'] ? 0 : 1)
