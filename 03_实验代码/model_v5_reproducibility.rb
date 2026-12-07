#!/usr/bin/env ruby
# frozen_string_literal: true

# Generate or verify a full development reproducibility manifest and secret scan.
require 'json'
require 'digest'
require 'fileutils'
require 'time'

abort 'usage: model_v5_reproducibility.rb PROJECT_ROOT generate|verify' unless ARGV.length == 2
project, mode = ARGV
abort 'mode must be generate or verify' unless %w[generate verify].include?(mode)
root = File.join(project, '21_model_development')
manifest_path = File.join(root, 'results', 'reproducibility_manifest_v5.json')
secret_path = File.join(root, 'results', 'secret_scan_v5.json')
paths = Dir.glob(File.join(root, '**', '*')).select { |path| File.file?(path) && !File.symlink?(path) }
paths.delete(manifest_path)
paths.delete(secret_path)
script_paths = Dir.glob(File.join(project, '03_实验代码', 'model_v*.rb')) +
               Dir.glob(File.join(project, '03_实验代码', 'model_v*.py')) +
               %w[semantic_v1_adjudicate.rb remote_openai_client_v1.py local_qwen_client_v2.py v_enriched_v1_merge_select.rb].map { |name| File.join(project, '03_实验代码', name) }
paths.concat(script_paths.select { |path| File.file?(path) && !File.symlink?(path) })
%w[stratified_sample.json selection_gate.json combined_semantic_records.jsonl].each do |name|
  candidate = File.join(project, '20_v_enriched_extension', 'results', name)
  paths << candidate if File.file?(candidate)
end
review_manifest = File.join(root, 'independent_native_review', 'review_manifest.json')
if File.file?(review_manifest)
  review = JSON.parse(File.binread(review_manifest))
  review['records'].each do |record|
    paths << record['trajectory_path'] if record['trajectory_path'] && File.file?(record['trajectory_path'])
    patch = record['patch_path_for_file_role_only']
    paths << patch if patch && File.file?(patch)
  end
end
paths = paths.uniq.sort
secret_rules = {
  'BEARER_TOKEN' => /Bearer\s+[A-Za-z0-9_.\-]{16,}/,
  'OPENAI_STYLE_KEY' => /sk-[A-Za-z0-9_\-]{16,}/,
  'ASSIGNED_API_KEY' => /api[_-]?key\s*[:=]\s*["'][A-Za-z0-9_\-]{16,}["']/i
}
exact_secrets = {}
current_key = '/tmp/alba_model_dev_v2_key'
exact_secrets['POD_TRANSFER_TOKEN'] = File.read(current_key).strip if File.file?(current_key)
findings = []
paths.each do |path|
  next if File.size(path) > 16 * 1024 * 1024
  begin
    text = File.binread(path)
    secret_rules.each do |rule, regex|
      count = text.scan(regex).length
      findings << { 'path' => path, 'rule' => rule, 'count' => count } if count.positive?
    end
    exact_secrets.each do |rule, secret|
      next if secret.empty?
      count = text.scan(secret).length
      findings << { 'path' => path, 'rule' => rule, 'count' => count } if count.positive?
    end
  rescue Encoding::CompatibilityError
    findings << { 'path' => path, 'rule' => 'BINARY_REVIEW_REQUIRED', 'count' => 1 }
  end
end
secret_report = {
  'schema_version' => 'model_development_secret_scan_v5',
  'files_scanned' => paths.length,
  'findings' => findings,
  'finding_count' => findings.length,
  'secret_content_included' => false,
  'passed' => findings.empty?,
  'icml_ready' => false
}
File.write(secret_path, JSON.pretty_generate(secret_report) + "\n")
file_records = paths.map do |path|
  {
    'path' => path.delete_prefix("#{project}/"), 'bytes' => File.size(path),
    'sha256' => Digest::SHA256.file(path).hexdigest
  }
end
manifest = {
  'schema_version' => 'model_development_reproducibility_manifest_v5',
  'generated_at' => Time.now.utc.iso8601,
  'file_count' => file_records.length,
  'total_bytes' => file_records.sum { |row| row['bytes'] },
  'files' => file_records,
  'secret_scan' => {
    'path' => secret_path.delete_prefix("#{project}/"),
    'sha256' => Digest::SHA256.file(secret_path).hexdigest,
    'finding_count' => findings.length, 'passed' => findings.empty?
  },
  'model_artifact' => {
    'model_id' => 'Qwen/Qwen2.5-32B-Instruct',
    'revision' => '5ede1c97bbab6ce5cda5812749b4c0bdf79b18dd',
    'weights_included' => false,
    'file_manifest' => '21_model_development/results/model_file_manifest.json'
  },
  'scope' => '72 selected development packages, native trajectories, patches, reference artifacts, all v5 work/raw/results and implementation scripts; not full public pool or model weights',
  'reproduction_authorized' => findings.empty?,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
if mode == 'generate'
  raise 'reproducibility manifest already exists' if File.exist?(manifest_path)
  File.write(manifest_path, JSON.pretty_generate(manifest) + "\n")
  puts JSON.generate({ file_count: file_records.length, secret_findings: findings.length, reproduction_authorized: manifest['reproduction_authorized'] })
  exit(findings.empty? ? 0 : 1)
else
  raise 'manifest missing' unless File.file?(manifest_path)
  expected = JSON.parse(File.binread(manifest_path))
  errors = []
  expected['files'].each do |record|
    path = File.join(project, record['path'])
    if !File.file?(path)
      errors << "missing: #{record['path']}"
    elsif Digest::SHA256.file(path).hexdigest != record['sha256']
      errors << "hash changed: #{record['path']}"
    end
  end
  current_report = JSON.parse(File.binread(secret_path))
  errors << 'secret scan findings present' unless current_report['passed']
  result = {
    'schema_version' => 'model_development_reproducibility_verify_v5',
    'passed' => errors.empty?, 'errors' => errors,
    'checked_files' => expected['files'].length,
    'secret_findings' => current_report['finding_count'],
    'icml_ready' => false
  }
  verify_path = File.join(root, 'results', 'reproducibility_verify_v5.json')
  File.write(verify_path, JSON.pretty_generate(result) + "\n")
  puts JSON.generate(result)
  exit(errors.empty? ? 0 : 1)
end
