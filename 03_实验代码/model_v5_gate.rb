#!/usr/bin/env ruby
# frozen_string_literal: true

# Compute the development machine gate without translating execution into readiness.
require 'json'
require 'digest'
require_relative 'model_v5_common'

abort 'usage: model_v5_gate.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
ModelV5.verify_analysis_freeze(project)
root = File.join(project, '21_model_development')
completion = JSON.parse(File.binread(File.join(root, 'results', "grid_completion_v5_#{model}.json")))
candidate = JSON.parse(File.binread(File.join(root, 'results', "candidate_freeze_v5_#{model}.json")))
scored_path = File.join(root, 'results', "scored_summary_v5_#{model}.json")
scored = JSON.parse(File.binread(scored_path))
review = JSON.parse(File.binread(File.join(root, 'independent_native_review', 'agreement_summary.json')))
cost = JSON.parse(File.binread(File.join(root, 'results', 'cost_summary_v5.json')))
blinding = JSON.parse(File.binread(File.join(root, 'results', 'blinding_verification_v5.json')))
corruption = JSON.parse(File.binread(File.join(root, 'results', 'proof_corruption_v5.json')))
identity = JSON.parse(File.binread(File.join(root, 'results', 'model_identity_verification.json')))
merge = JSON.parse(File.binread(File.join(root, 'results', "localhost_merge_v5_#{model}.json")))
primary = scored['primary']
direct = scored.dig('methods', 'direct')
local = scored.dig('methods', 'local')
cascade = scored.dig('methods', 'cascade')
sensitivity = scored.dig('independent_native_review', 'sensitivity_excluding_disputed_packages')
secondary = scored['comparisons'].find { |row| row['role'] == 'secondary_local_minus_direct' }
baseline_status = scored.dig('coverage_matched_baseline_rule', 'status')
checks = {
  'grid_complete_72' => completion['planned_packages'] == 72 && completion['completed_evaluation_packages'] == 72,
  'candidate_frozen_before_reference' => candidate['status'] == 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED' && scored['candidate_freeze_verified_before_reference_read'],
  'independent_review_complete_72' => review['full_72_native_cases_individually_reviewed'] && review['cases'] == 72,
  'primary_denominator_not_filtered' => review['disagreements_removed_from_primary_denominator'] == false,
  'blinding_passed' => blinding['passed'],
  'proof_corruption_passed' => corruption['passed'],
  'cost_cap_not_exceeded' => cost['development_cap_exceeded'] == false,
  'baseline_infeasible_explicit' => baseline_status == 'INFEASIBLE_CASCADE_EXCEEDS_DIRECT',
  'primary_not_significant' => primary['holm_adjusted_p'] >= 0.05 && primary['cluster_bootstrap_95_percent_interval'][0] <= 0 && primary['cluster_bootstrap_95_percent_interval'][1] >= 0,
  'local_significantly_worse' => secondary['mean_difference_right_minus_left'] < 0 && secondary['holm_adjusted_p'] < 0.05,
  'false_compliance_not_reduced' => direct['false_compliance'] == cascade['false_compliance'],
  'cascade_provenance_complete' => direct['unsupported_definitive_public_revalidation'] == 52 && cascade['unsupported_definitive_public_revalidation'] == 51 && cascade['proof_valid'] == 2,
  'sensitivity_no_cascade_advantage' => sensitivity.dig('direct', 'identifiable_correct_coverage') == sensitivity.dig('cascade', 'identifiable_correct_coverage'),
  'localhost_rejections_preserved' => merge['rejected_count'] == 4 && merge['merged_count'] == 9,
  'model_legacy_provenance_not_overclaimed' => identity['legacy_comparison_status'] == 'UNRESOLVED_ALGORITHM_AND_PER_FILE_HISTORY_NOT_RECORDED',
  'physical_attempt_completeness_not_overclaimed' => cost['physical_attempt_accounting_complete'] == false,
  'actual_invoice_not_measured' => cost.dig('pod_lifecycle', 'actual_invoice') == 'not_measured'
}
development_complete = checks.values.all?
gate = {
  'schema_version' => 'model_development_gate_v5', 'model' => model,
  'status' => development_complete ? 'DEVELOPMENT_COMPLETE_NO_FORMAL_BATCH' : 'DEVELOPMENT_BLOCKED_IMPLEMENTATION_REVIEW',
  'development_complete' => development_complete,
  'eligible_to_propose_formal_batch' => false,
  'formal_batch_authorized' => false,
  'checks' => checks,
  'headline_metrics' => {
    'direct_icc' => direct['identifiable_correct_coverage'],
    'local_icc' => local['identifiable_correct_coverage'],
    'cascade_icc' => cascade['identifiable_correct_coverage'],
    'primary_cascade_minus_direct' => primary['mean_difference_right_minus_left'],
    'primary_holm_adjusted_p' => primary['holm_adjusted_p'],
    'primary_bootstrap_95_percent_interval' => primary['cluster_bootstrap_95_percent_interval'],
    'local_minus_direct' => secondary['mean_difference_right_minus_left'],
    'local_minus_direct_holm_adjusted_p' => secondary['holm_adjusted_p'],
    'direct_false_compliance' => direct['false_compliance'],
    'cascade_false_compliance' => cascade['false_compliance'],
    'direct_unsupported_definitive' => direct['unsupported_definitive_public_revalidation'],
    'cascade_unsupported_definitive' => cascade['unsupported_definitive_public_revalidation'],
    'cascade_proof_valid' => cascade['proof_valid'],
    'direct_definitive_rate' => direct['definitive_rate'],
    'cascade_definitive_rate' => cascade['definitive_rate'],
    'local_proof_valid' => local['proof_valid'],
    'cascade_local_proof_paths' => cascade['cascade_paths'],
    'sensitivity_direct_icc' => sensitivity.dig('direct', 'identifiable_correct_coverage'),
    'sensitivity_cascade_icc' => sensitivity.dig('cascade', 'identifiable_correct_coverage'),
    'independent_label_agreement' => review['label_agreement'],
    'independent_joint_step_exact_rate' => review['joint_step_exact_rate'],
    'independent_joint_label_and_step_agreement' => review['joint_label_and_step_agreement'],
    'disputed_packages' => review['disputed_package_ids'].length,
    'baseline_status' => baseline_status,
    'known_combined_cost_usd' => cost['known_combined_cost_usd'],
    'unique_provider_calls' => cost['unique_provider_calls'],
    'known_physical_attempts' => cost['known_physical_attempts']
  },
  'supported_claims' => [
    'All 72 development packages have direct/local/cascade results with no chunk-level failure and four local length NVOs.',
    'Local is significantly worse than direct on cluster-equal ICC.',
    'No statistically or independently robust cascade improvement is established; sensitivity has identical direct and cascade ICC.',
    'Direct and cascade have the same 15 false-compliance outputs; 51 of 53 cascade definitive outputs inherit unsupported direct fallbacks.',
    'Coverage-matched abstention is infeasible because cascade has more definitive outputs than direct.',
    'Known cost is below the development cap, but invoice and complete physical-attempt accounting are not measured.',
    'The independent native review is model-assisted, not human gold, and has material disagreements.'
  ],
  'forbidden_claims' => [
    'cascade superiority or formal-batch readiness',
    'ICML readiness or production external validity',
    'global checker soundness or human gold',
    'actual invoice totals or complete physical-attempt accounting',
    'coverage-matched abstention excluded the less-decisive alternative explanation',
    'legacy per-file model weight equivalence'
  ],
  'required_next_steps' => [
    'Independently adjudicate the 23 label/step disagreements before any confirmatory reference freeze.',
    'Redesign local extraction/proof coverage and evaluate it in a new development split before any larger batch.',
    'Do not start a same-method formal confirmation batch.'
  ],
  'scored_summary_sha256' => Digest::SHA256.file(scored_path).hexdigest,
  'candidate_freeze_sha256' => Digest::SHA256.file(File.join(root, 'results', "candidate_freeze_v5_#{model}.json")).hexdigest,
  'independent_review_sha256' => Digest::SHA256.file(File.join(root, 'independent_native_review', 'agreement_summary.json')).hexdigest,
  'cost_summary_sha256' => Digest::SHA256.file(File.join(root, 'results', 'cost_summary_v5.json')).hexdigest,
  'production_external_validity' => 'open',
  'global_checker_soundness' => 'open',
  'icml_ready' => false
}
path = File.join(root, 'results', 'development_gate_v5.json')
raise 'development gate already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(gate) + "\n")
puts JSON.generate({ status: gate['status'], development_complete: development_complete, checks: checks })
exit(development_complete ? 0 : 1)
