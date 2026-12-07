#!/usr/bin/env ruby
# frozen_string_literal: true

# Delivery-only manifest update for clarified narratives and pod cleanup metadata.
require 'json'
require 'digest'
require 'time'

abort 'usage: update_natural_manifest_delivery.rb PROJECT_ROOT' unless ARGV.length == 1
root = File.expand_path(ARGV[0])
natural = File.join(root, '15_icml_completion', 'natural_pydantic')
manifest_path = File.join(natural, 'reproducibility_manifest.json')
manifest = JSON.parse(File.binread(manifest_path))
allowed = {
  '15_icml_completion/natural_pydantic/negative_results.md' => 'historical H100 status clarified',
  '15_icml_completion/natural_pydantic/results/a100_96/decision_report.md' => 'historical H100 status clarified',
  '15_icml_completion/pod_session_a100.json' => 'resource cleanup metadata',
  '15_icml_completion/pod_session_h100.json' => 'resource cleanup metadata'
}
changes = []
unexpected = []
updated_files = {}
manifest['files'].each do |relative, expected|
  path = File.join(root, relative)
  actual = File.file?(path) ? { 'bytes' => File.size(path), 'sha256' => Digest::SHA256.file(path).hexdigest } : nil
  if actual != expected && !allowed.key?(relative)
    unexpected << { 'path' => relative, 'expected' => expected, 'actual' => actual }
  elsif actual != expected
    changes << { 'path' => relative, 'reason' => allowed[relative], 'before' => expected, 'after' => actual }
  end
  updated_files[relative] = actual
end
secret_rules = {
  'private_key' => /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/,
  'bearer_token' => /authorization["'\s:]+bearer\s+[a-z0-9_\-.]{12,}/i,
  'openai_style_key' => /\bsk-[a-zA-Z0-9_-]{16,}\b/,
  'runpod_key_assignment' => /RUNPOD_API_KEY["'\s]*[:=]["'\s]*[a-zA-Z0-9_-]{12,}/i,
  'hf_key_assignment' => /HF_TOKEN["'\s]*[:=]["'\s]*hf_[a-zA-Z0-9]{12,}/i
}
secret_findings = []
Dir.glob(File.join(natural, '**', '*'), File::FNM_DOTMATCH).sort.each do |path|
  next unless File.file?(path) && path != manifest_path && !path.split(File::SEPARATOR).include?('__pycache__')
  next unless %w[.json .jsonl .md .txt .log .py .rb].include?(File.extname(path))
  text = File.binread(path).force_encoding('UTF-8')
  text = text.scrub unless text.valid_encoding?
  secret_rules.each do |rule, pattern|
    secret_findings << { 'path' => path.delete_prefix(root + '/'), 'rule' => rule } if text.match?(pattern)
  end
end
if !unexpected.empty? || !secret_findings.empty? || updated_files.values.any?(&:nil?)
  File.write(File.join(root, '15_icml_completion', 'reproducibility', 'natural_delivery_update_rejected.json'), JSON.pretty_generate({ 'passed' => false, 'unexpected' => unexpected, 'secret_findings' => secret_findings }) + "\n")
  abort JSON.generate({ 'passed' => false, 'unexpected_count' => unexpected.length, 'secret_finding_count' => secret_findings.length })
end
manifest['files'] = updated_files
manifest['secret_findings'] = []
manifest['delivery_updated_at'] = Time.now.utc.iso8601
manifest['delivery_update_reason'] = 'Narrative status clarification and resource cleanup metadata only; no raw episode, result, verifier, protocol, or model evidence changed'
manifest['delivery_changes'] = changes
File.write(manifest_path, JSON.pretty_generate(manifest) + "\n")
verify = JSON.parse(File.binread(manifest_path))
mismatches = []
verify['files'].each do |relative, expected|
  path = File.join(root, relative)
  actual = File.file?(path) ? { 'bytes' => File.size(path), 'sha256' => Digest::SHA256.file(path).hexdigest } : nil
  mismatches << relative unless actual == expected
end
passed = mismatches.empty? && verify['files'].length == 10_911 && verify['secret_findings'] == []
puts JSON.generate({ 'passed' => passed, 'files' => verify['files'].length, 'allowed_changes' => changes, 'mismatches' => mismatches, 'secret_findings' => [] })
exit(passed ? 0 : 1)
