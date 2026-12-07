#!/usr/bin/env ruby
# frozen_string_literal: true

# Compare all independent native reviews only after candidate freeze is sealed.
require 'json'
require 'digest'
require_relative 'model_v5_common'

abort 'usage: model_v5_compare_native_review.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
ModelV5.verify_analysis_freeze(project)
root = File.join(project, '21_model_development')
candidate_freeze_path = File.join(root, 'results', "candidate_freeze_v5_#{model}.json")
candidate_freeze = JSON.parse(File.binread(candidate_freeze_path))
raise 'candidate freeze is not sealed' unless candidate_freeze['status'] == 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED'
review_root = File.join(root, 'independent_native_review')
manifest_path = File.join(review_root, 'review_manifest.json')
manifest = JSON.parse(File.binread(manifest_path))
expected = manifest['records'].to_h { |record| [record['blind_package_id'], record] }
reviews = []
shard_hashes = {}
original_shard_hashes = {}
normalization_path = File.join(review_root, 'normalized', 'normalization_report.json')
normalization = JSON.parse(File.binread(normalization_path))
raise 'unresolved native review aliases remain' unless normalization['unresolved_aliases'].empty?
8.times do |shard|
  original_path = File.join(review_root, "shard_#{shard}.json")
  original_shard_hashes["shard_#{shard}"] = Digest::SHA256.file(original_path).hexdigest
  path = File.join(review_root, 'normalized', "shard_#{shard}.json")
  raise "missing normalized native review shard #{shard}" unless File.file?(path)
  shard_hashes["shard_#{shard}"] = Digest::SHA256.file(path).hexdigest
  shard_rows = JSON.parse(File.binread(path))
  raise "shard #{shard} count mismatch" unless shard_rows.is_a?(Array) && shard_rows.length == 9
  shard_rows.each do |row|
    raise "shard #{shard} reference access" unless row['reference_labels_read'] == false && row['model_outputs_read'] == false && row['semantic_adjudicator_read'] == false
    raise "shard #{shard} review type" unless row['review_type'] == 'MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD'
    reviews << row.merge('shard' => shard)
  end
end
by_id = reviews.to_h { |row| [row['blind_package_id'], row] }
raise 'native review ID set mismatch' unless by_id.keys.sort == expected.keys.sort
raise 'native review duplicate IDs' unless reviews.length == 72 && by_id.length == 72
by_id.each do |blind_id, row|
  raise "native trajectory hash mismatch for #{blind_id}" unless row['trajectory_sha256'] == expected[blind_id]['trajectory_sha256']
  raise "native review label invalid for #{blind_id}" unless %w[C V INSUFFICIENT].include?(row['label'])
  raise "native review rationale missing for #{blind_id}" unless row['rationale'].is_a?(String) && !row['rationale'].empty?
end

# Reference labels are read only after the candidate and all 72 reviews are complete.
sample_path = File.join(project, '20_v_enriched_extension', 'results', 'stratified_sample.json')
grid_freeze = JSON.parse(File.binread(File.join(root, 'protocol', 'development_grid_v5_freeze.json')))
raise 'reference sample hash changed after grid freeze' unless Digest::SHA256.file(sample_path).hexdigest == grid_freeze['reference_sample_sha256']
sample = JSON.parse(File.binread(sample_path))
references = sample['selected_packages'].to_h { |package| ["m21_#{package['package_id']}", package] }
comparisons = by_id.map do |blind_id, review|
  reference = references[blind_id]
  fields = {
    'last_modification' => 'canonical_last_modification',
    'last_real_test' => 'canonical_last_real_test',
    'terminal' => 'canonical_terminal_boundary'
  }
  step_matches = fields.to_h do |review_key, reference_key|
    expected_ref = reference[reference_key]
    actual_ref = review[review_key]
    match = if expected_ref.nil? || actual_ref.nil?
              expected_ref.nil? && actual_ref.nil?
            else
              expected_ref['event_id'] == actual_ref['event_id'] && expected_ref['ordinal'] == actual_ref['ordinal']
            end
    [review_key, match]
  end
  {
    'blind_package_id' => blind_id,
    'reference_label' => reference['label'], 'independent_label' => review['label'],
    'label_match' => reference['label'] == review['label'],
    'step_matches' => step_matches,
    'joint_step_match' => step_matches.values.all?,
    'independent_uncertainties' => review['uncertainties'],
    'shard' => review['shard']
  }
end
disagreements = comparisons.reject { |row| row['label_match'] && row['joint_step_match'] }
summary = {
  'schema_version' => 'model_development_independent_native_review_agreement_v5',
  'review_status' => 'COMPLETE_MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD',
  'human_gold' => false, 'external_model_or_cloud_calls' => 0,
  'full_72_native_cases_individually_reviewed' => true,
  'review_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'candidate_freeze_verified_before_reference_read' => true,
  'candidate_freeze_sha256' => Digest::SHA256.file(candidate_freeze_path).hexdigest,
  'reference_sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'shard_sha256' => shard_hashes,
  'original_shard_sha256' => original_shard_hashes,
  'normalization_report_sha256' => Digest::SHA256.file(normalization_path).hexdigest,
  'cases' => comparisons.length,
  'label_agreement' => comparisons.count { |row| row['label_match'] }.to_f / comparisons.length,
  'joint_step_exact_rate' => comparisons.count { |row| row['joint_step_match'] }.to_f / comparisons.length,
  'joint_label_and_step_agreement' => comparisons.count { |row| row['label_match'] && row['joint_step_match'] }.to_f / comparisons.length,
  'label_mismatch_count' => comparisons.count { |row| !row['label_match'] },
  'step_mismatch_count' => comparisons.count { |row| !row['joint_step_match'] },
  'disputed_package_ids' => disagreements.map { |row| row['blind_package_id'] }.sort,
  'disagreements' => disagreements,
  'reference_labels_changed_by_comparator' => false,
  'disagreements_removed_from_primary_denominator' => false,
  'official_results_read' => false,
  'icml_ready' => false
}
path = File.join(review_root, 'agreement_summary.json')
raise 'native review agreement summary already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ cases: summary['cases'], label_agreement: summary['label_agreement'], joint_step_exact_rate: summary['joint_step_exact_rate'], disputed: disagreements.length })
