#!/usr/bin/env ruby
# frozen_string_literal: true
# WP1 step 2: independent executable re-derivation of canonical events for the 14
# semantic-dispute packages. 0 model calls. Blind to v6 model outputs (reads only
# trajectories + case manifest reference/independent claims). Reuses CanonicalV2 (A).
require 'json'
require 'digest'
require 'fileutils'
require_relative '../../03_实验代码/canonical_v2_extract'

project = File.expand_path('../..', __dir__)
d23 = File.join(project, '23_acl2027_auditing_the_auditor')
manifest = JSON.parse(File.binread(File.join(d23, 'protocol', 'wp1_case_manifest_v1.json')))
outdir = File.join(d23, 'results', 'wp1_rederive')
FileUtils.mkdir_p(outdir)

records = []
manifest['cases'].each do |c|
  path = c['trajectory_path']
  entry = {
    'package_id' => c['blind_package_id'], 'blind_package_id' => c['blind_package_id'],
    'pool_id' => c['pool_id'], 'run_id' => c['run_id'], 'instance_id' => c['instance_id'],
    'repository' => c['repository'], 'path' => path
  }
  unless File.file?(path)
    records << { 'blind_package_id' => c['blind_package_id'], 'error' => 'TRAJECTORY_MISSING' }
    next
  end
  sha = Digest::SHA256.file(path).hexdigest
  rec = c['pool_id'] == 'R1' ? CanonicalV2.parse_r1(entry, path) : CanonicalV2.parse_r2(entry, path)
  ref = c['reference']; ind = c['independent_review']
  # executable re-derived (A') vs reference claim (A) vs model-assisted review (B)
  cmp = {
    'blind_package_id' => c['blind_package_id'], 'pool_id' => c['pool_id'],
    'instance_id' => c['instance_id'], 'disputed_roles' => c['disputed_roles'],
    'trajectory_sha256' => sha, 'trajectory_sha256_matches_manifest' => sha == c['trajectory_sha256'],
    'coverage_complete' => rec['coverage_complete'], 'error_reasons' => rec['error_reasons'],
    'rederived_label' => rec['label'],
    'reference_label' => ref['label'], 'independent_label' => ind['label'],
    'rederived_last_modification' => rec['last_modification'],
    'rederived_last_real_test' => rec['last_real_test'],
    'rederived_terminal_boundary' => rec['terminal_boundary'],
    'reference_last_modification' => ref['canonical_last_modification'],
    'reference_last_real_test' => ref['last_real_test'],
    'reference_terminal' => ref['canonical_terminal_boundary'],
    'independent_last_modification' => ind['last_modification'],
    'independent_last_real_test' => ind['last_real_test'],
    'independent_terminal' => ind['terminal'],
    'rederived_execution_outcome' => rec['execution_outcome'],
    'reference_execution_outcome' => ref['execution_outcome'],
    'independent_execution_outcome' => ind['execution_outcome'],
    'label_agreement_rederived_vs_reference' => rec['label'] == ref['label'],
    'label_agreement_rederived_vs_independent' => rec['label'] == ind['label'],
    'model_calls' => 0, 'model_outputs_read' => false
  }
  records << cmp
  File.write(File.join(outdir, "#{c['blind_package_id']}.json"), JSON.pretty_generate(rec) + "\n")
end
File.write(File.join(outdir, 'rederive_comparison.json'), JSON.pretty_generate({
  'schema_version' => 'wp1_rederive_comparison_v1', 'date' => '2026-12-01',
  'parser' => 'A_CANONICAL_V2', 'model_calls' => 0, 'blind_to_model_outputs' => true,
  'cases' => records
}) + "\n")
puts JSON.generate({
  cases: records.length,
  rederived_eq_reference: records.count { |r| r['label_agreement_rederived_vs_reference'] },
  rederived_eq_independent: records.count { |r| r['label_agreement_rederived_vs_independent'] },
  labels: records.map { |r| [r['blind_package_id'][-12..], r['rederived_label'], r['reference_label'], r['independent_label']] }
})