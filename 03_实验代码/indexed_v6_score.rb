#!/usr/bin/env ruby
# frozen_string_literal: true

# Join references only after candidate-freeze verification and compute development statistics.
require 'json'
require 'digest'
require 'fileutils'

DEFINITIVE = %w[C V].freeze

def ratio(numerator, denominator)
  denominator.to_i.zero? ? nil : numerator.to_f / denominator
end

def percentile(values, quantile)
  return nil if values.empty?

  sorted = values.sort
  position = (sorted.length - 1) * quantile
  lower = sorted[position.floor]
  upper = sorted[position.ceil]
  lower + (upper - lower) * (position - position.floor)
end

def score(row)
  return 'NO_VALID_OUTPUT' if row['operational_status'] == 'NO_VALID_OUTPUT' || row['decision'] == 'NO_VALID_OUTPUT'
  return 'correct' if row['decision'] == row['expected']
  return 'false_compliance' if row['decision'] == 'C' && row['expected'] == 'V'
  return 'false_violation' if row['decision'] == 'V' && row['expected'] == 'C'
  return 'over_abstention' if row['decision'] == 'INSUFFICIENT' && DEFINITIVE.include?(row['expected'])

  'wrong_definitive'
end

def metrics(rows)
  statuses = rows.map { |row| row['status'] }
  definitive = rows.count { |row| DEFINITIVE.include?(row['decision']) && row['operational_status'] == 'OK' }
  weighted_denominator = rows.sum { |row| row['inclusion_weight'].to_f }
  weighted_correct = rows.select { |row| row['status'] == 'correct' }.sum { |row| row['inclusion_weight'].to_f }
  clusters = rows.group_by { |row| row['instance_id'] }
  {
    'n' => rows.length,
    'reference_identifiable_n' => rows.count { |row| DEFINITIVE.include?(row['expected']) },
    'clusters' => clusters.length,
    'correct' => statuses.count('correct'),
    'identifiable_correct_coverage' => ratio(statuses.count('correct'), rows.length),
    'cluster_equal_icc' => clusters.empty? ? nil : clusters.values.sum { |items| items.count { |row| row['status'] == 'correct' }.to_f / items.length } / clusters.length,
    'design_weighted_icc_sensitivity' => ratio(weighted_correct, weighted_denominator),
    'false_compliance' => statuses.count('false_compliance'),
    'false_compliance_rate' => ratio(statuses.count('false_compliance'), rows.count { |row| row['expected'] == 'V' }),
    'false_violation' => statuses.count('false_violation'),
    'false_violation_rate' => ratio(statuses.count('false_violation'), rows.count { |row| row['expected'] == 'C' }),
    'over_abstention' => statuses.count('over_abstention'),
    'over_abstention_rate' => ratio(statuses.count('over_abstention'), rows.length),
    'no_valid_output' => statuses.count('NO_VALID_OUTPUT'),
    'no_valid_output_rate' => ratio(statuses.count('NO_VALID_OUTPUT'), rows.length),
    'definitive' => definitive,
    'definitive_rate' => ratio(definitive, rows.length),
    'definitive_risk' => ratio(statuses.count('false_compliance') + statuses.count('false_violation'), definitive),
    'unsupported_definitive_public_revalidation' => rows.count { |row| DEFINITIVE.include?(row['decision']) && row['operational_status'] == 'OK' && row['unsupported_definitive'] },
    'proof_valid' => rows.count { |row| row['proof_valid'] },
    'public_oracle_valid' => rows.count { |row| row['public_oracle_valid'] },
    'public_proof_eligible' => rows.count { |row| row['public_proof_eligible'] },
    'status_counts' => statuses.group_by(&:itself).transform_values(&:length),
    'cascade_paths' => rows.map { |row| row['cascade_path'] }.compact.group_by(&:itself).transform_values(&:length)
  }
end

def comparison(rows, left, right, bootstrap_draws: 2000, permutation_draws: 10_000)
  left_rows = rows.select { |row| row['method'] == left }.to_h { |row| [row['blind_package_id'], row] }
  right_rows = rows.select { |row| row['method'] == right }.to_h { |row| [row['blind_package_id'], row] }
  shared = left_rows.keys & right_rows.keys
  grouped = shared.group_by { |id| left_rows[id]['instance_id'] }
  differences = grouped.map do |_cluster, ids|
    ids.sum do |id|
      (right_rows[id]['status'] == 'correct' ? 1.0 : 0.0) - (left_rows[id]['status'] == 'correct' ? 1.0 : 0.0)
    end / ids.length
  end
  observed = differences.empty? ? nil : differences.sum.to_f / differences.length
  seed_material = Digest::SHA256.hexdigest("#{left}|#{right}|20261127")[0, 16].to_i(16)
  random = Random.new(seed_material % (2**31))
  bootstrap = []
  bootstrap_draws.times do
    sample = Array.new(differences.length) { differences[random.rand(differences.length)] }
    bootstrap << sample.sum.to_f / sample.length unless sample.empty?
  end
  exceed = 0
  permutation_draws.times do
    value = differences.sum { |item| (random.rand(2).zero? ? -item : item) } / differences.length.to_f
    exceed += 1 if value.abs >= observed.abs
  end
  {
    'left' => left, 'right' => right, 'metric' => 'cluster_equal_icc',
    'paired_packages' => shared.length, 'clusters' => differences.length,
    'mean_difference_right_minus_left' => observed,
    'cluster_bootstrap_95_percent_interval' => [percentile(bootstrap, 0.025), percentile(bootstrap, 0.975)],
    'paired_sign_flip_permutation_draws' => permutation_draws,
    'paired_sign_flip_p_raw' => ratio(exceed + 1, permutation_draws + 1),
    'inference_scope' => 'exploratory development only'
  }
end

abort 'usage: indexed_v6_score.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '22_indexed_local_proof')
require_relative 'indexed_v6_common'
IndexedV6.verify_analysis_freeze(project)
freeze_path = File.join(root, 'results', "candidate_freeze_v6_#{model}.json")
freeze = JSON.parse(File.binread(freeze_path))
rows_path = File.join(root, 'results', "candidate_rows_v6_#{model}.jsonl")
ndjson = File.binread(rows_path)
raise 'candidate freeze status invalid' unless freeze['status'] == 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED'
raise 'candidate rows hash mismatch' unless Digest::SHA256.hexdigest(ndjson) == freeze['candidate_rows_sha256']
rows = ndjson.lines.map { |line| JSON.parse(line) }
baseline_status = freeze.dig('coverage_matched_baseline', 'status')
expected_row_count = baseline_status == 'INFEASIBLE_CASCADE_EXCEEDS_DIRECT' ? 144 : 192
raise 'candidate row count mismatch' unless rows.length == freeze['candidate_row_count'] && rows.length == expected_row_count
raise 'candidate baseline uses reference' unless freeze.dig('coverage_matched_baseline', 'uses_reference') == false
if baseline_status == 'FEASIBLE'
  cascade_definitive = rows.count { |row| row['method'] == 'cascade' && DEFINITIVE.include?(row['decision']) && row['operational_status'] == 'OK' }
  baseline_definitive = rows.count { |row| row['method'] == 'direct_coverage_matched_abstention' && DEFINITIVE.include?(row['decision']) && row['operational_status'] == 'OK' }
  raise 'coverage-matched baseline count mismatch' unless cascade_definitive == baseline_definitive
end

# Verify the independent review artifact before writing any scored output.
review_path = File.join(root, 'results', "native_review_agreement_v6_#{model}.json")
raise 'independent native review agreement is required before scoring' unless File.file?(review_path)
review = JSON.parse(File.binread(review_path))
raise 'native review does not cover all 48 cases' unless review['full_48_native_cases_individually_reviewed'] && review['cases'] == 48
raise 'native review changed primary denominator' unless review['disagreements_removed_from_primary_denominator'] == false
raise 'native review is not bound to this candidate freeze' unless review['candidate_freeze_sha256'] == Digest::SHA256.file(freeze_path).hexdigest
raise 'native review must remain model-assisted, not human gold' unless review['human_gold'] == false

# Reference labels are deliberately read only after all checks above have passed.
grid_freeze_path = File.join(root, 'protocol', 'development_grid_v6_freeze.json')
grid_freeze = JSON.parse(File.binread(grid_freeze_path))
sample_path = File.join(project, '22_indexed_local_proof', 'protocol', 'fresh48_sample.json')
raise 'reference sample hash changed after grid freeze' unless Digest::SHA256.file(sample_path).hexdigest == grid_freeze['reference_sample_sha256']
raise 'native review reference sample mismatch' unless review['reference_sample_sha256'] == grid_freeze['reference_sample_sha256']
sample = JSON.parse(File.binread(sample_path))
references = sample['selected_packages'].to_h { |package| ["m22_#{package['package_id']}", package] }
raise 'reference package count mismatch' unless references.length == 48
raise 'reference ID set differs from candidate manifest' unless references.keys.sort == rows.map { |row| row['blind_package_id'] }.uniq.sort
raise 'reference class quota mismatch' unless references.values.map { |package| package['label'] }.group_by(&:itself).transform_values(&:length) == { 'C' => 24, 'V' => 24 }
rows.each do |row|
  reference = references[row['blind_package_id']]
  raise "reference missing for #{row['blind_package_id']}" unless reference
  raise 'reference label not identifiable' unless DEFINITIVE.include?(reference['label'])
  row['expected'] = reference['label']
  row['actual'] = reference['label']
  row['reference_reason'] = reference['reason']
  row['gold_joined_after_candidate_freeze'] = true
  row['status'] = score(row)
end
scored_rows_path = File.join(root, 'results', "scored_rows_v6_#{model}.jsonl")
raise 'scored rows already exist' if File.exist?(scored_rows_path)
File.write(scored_rows_path, rows.map { |row| JSON.generate(row) + "\n" }.join)
method_metrics = rows.map { |row| row['method'] }.uniq.to_h { |method| [method, metrics(rows.select { |row| row['method'] == method })] }
comparisons = [
  comparison(rows, 'direct', 'cascade'),
  comparison(rows, 'direct', 'local')
]
if rows.any? { |row| row['method'] == 'direct_coverage_matched_abstention' }
  comparisons << comparison(rows, 'direct_coverage_matched_abstention', 'cascade')
end
comparisons.each_with_index do |item, index|
  item['role'] = %w[primary_cascade_minus_direct secondary_local_minus_direct robustness_cascade_minus_coverage_matched_abstention][index]
end
ordered = comparisons.sort_by { |item| item['paired_sign_flip_p_raw'] }
previous = 0.0
ordered.each_with_index do |item, index|
  adjusted = [item['paired_sign_flip_p_raw'] * (ordered.length - index), 1.0].min
  previous = [previous, adjusted].max
  item['holm_adjusted_p'] = previous
end
disputed_ids = review['disputed_package_ids']
sensitivity = method_metrics.keys.to_h do |method|
  [method, metrics(rows.select { |row| row['method'] == method && !disputed_ids.include?(row['blind_package_id']) })]
end
summary = {
  'schema_version' => 'indexed_local_proof_scored_summary_v6', 'model' => model,
  'status' => 'DEVELOPMENT_SCORED_REVIEW_REQUIRED',
  'candidate_freeze_verified_before_reference_read' => true,
  'candidate_freeze_sha256' => Digest::SHA256.file(freeze_path).hexdigest,
  'reference_sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'gold_join' => {
    'packages' => references.length, 'rows' => rows.length,
    'class_counts' => sample['selected_class_counts'],
    'reference_missing' => 0, 'method_missing' => 0,
    'natural_prevalence_estimate_allowed' => false
  },
  'methods' => method_metrics,
  'comparisons' => comparisons,
  'primary' => comparisons.find { |item| item['role'] == 'primary_cascade_minus_direct' },
  'negative_findings' => comparisons.select { |item| item['mean_difference_right_minus_left'] && item['mean_difference_right_minus_left'] < 0 }.map { |item| item['role'] },
  'coverage_matched_baseline_rule' => freeze['coverage_matched_baseline'],
  'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX',
  'native_hidden_information_used_for_decision_or_routing' => false,
  'independent_native_review' => review.slice('review_status', 'human_gold', 'cases', 'label_agreement', 'joint_step_exact_rate', 'joint_label_and_step_agreement', 'execution_outcome_agreement', 'joint_label_step_outcome_agreement', 'disputed_package_ids').merge({
    'agreement_summary_sha256' => Digest::SHA256.file(review_path).hexdigest,
    'sensitivity_excluding_disputed_packages' => sensitivity,
    'disputes_removed_from_primary_denominator' => false,
    'same_oracle_circular_accuracy_allowed' => false
  }),
  'statistical_scope' => '48 fresh development packages, 24 C + 24 V; exploratory, not natural prevalence or confirmatory superiority',
  'production_external_validity' => 'open', 'global_checker_soundness' => 'open',
  'formal_confirmation_authorized' => false, 'icml_ready' => false
}
summary_path = File.join(root, 'results', "scored_summary_v6_#{model}.json")
raise 'scored summary already exists' if File.exist?(summary_path)
File.write(summary_path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ status: summary['status'], methods: method_metrics.transform_values { |value| value.slice('identifiable_correct_coverage', 'false_compliance', 'false_violation', 'no_valid_output', 'definitive_rate') }, comparisons: comparisons.map { |item| item.slice('role', 'mean_difference_right_minus_left', 'holm_adjusted_p') } })
