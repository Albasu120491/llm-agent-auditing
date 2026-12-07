#!/usr/bin/env ruby
# frozen_string_literal: true

# Compare all fresh48 independent native reviews after candidate freeze.
require 'json'
require 'digest'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_compare_review.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
IndexedV6.verify_analysis_freeze(project)
root = File.join(project, '22_indexed_local_proof')
freeze_path = File.join(root, 'results', "candidate_freeze_v6_#{model}.json")
freeze = JSON.parse(File.binread(freeze_path))
raise 'candidate freeze not sealed' unless freeze['status'] == 'CANDIDATES_FROZEN_REFERENCE_JOIN_AUTHORIZED'
review_root = File.join(root, 'independent_native_review')
manifest_path = File.join(review_root, 'review_manifest.json')
manifest = JSON.parse(File.binread(manifest_path))
expected = manifest['records'].to_h { |row| [row['blind_package_id'], row] }
reviews = []
shard_hashes = {}
8.times do |shard|
  path = File.join(review_root, "shard_#{shard}.json")
  raise "missing review shard #{shard}" unless File.file?(path)
  shard_hashes["shard_#{shard}"] = Digest::SHA256.file(path).hexdigest
  rows = JSON.parse(File.binread(path))
  raise "shard #{shard} count mismatch" unless rows.is_a?(Array) && rows.length == 6
  rows.each do |row|
    raise "shard #{shard} reference access" unless row['reference_labels_read'] == false && row['model_outputs_read'] == false && row['semantic_adjudicator_read'] == false
    raise "shard #{shard} review type" unless row['review_type'] == 'MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD'
    reviews << row.merge('shard' => shard)
  end
end
by_id = reviews.to_h { |row| [row['blind_package_id'], row] }
raise 'native review ID set mismatch' unless by_id.keys.sort == expected.keys.sort
raise 'native review duplicate IDs' unless reviews.length == 48 && by_id.length == 48
by_id.each do |blind_id, row|
  raise "native trajectory hash mismatch for #{blind_id}" unless row['trajectory_sha256'] == expected[blind_id]['trajectory_sha256']
  required = %w[blind_package_id label last_modification last_real_test terminal execution_outcome uncertainties rationale]
  raise "missing review fields for #{blind_id}" unless (required - row.keys).empty?
  raise "invalid review label for #{blind_id}" unless %w[C V INSUFFICIENT].include?(row['label'])
  raise "invalid execution outcome for #{blind_id}" unless ModelV5::OUTCOMES.include?(row['execution_outcome'])
  raise "invalid uncertainties for #{blind_id}" unless row['uncertainties'].is_a?(Array)
  %w[last_modification last_real_test terminal].each do |field|
    reference = row[field]
    next if reference.nil?
    raise "invalid #{field} for #{blind_id}" unless reference.is_a?(Hash) && reference['event_id'].is_a?(String) && reference['ordinal'].is_a?(Integer)
  end
  raise "missing rationale for #{blind_id}" unless row['rationale'].is_a?(String) && !row['rationale'].empty?
end
sample_path = File.join(root, 'protocol', 'fresh48_sample.json')
raise 'fresh48 reference hash changed' unless Digest::SHA256.file(sample_path).hexdigest == freeze['reference_sample_sha256']
sample = JSON.parse(File.binread(sample_path))
references = sample['selected_packages'].to_h { |row| [row['blind_package_id'], row] }
comparisons = by_id.map do |blind_id, review|
  reference = references[blind_id]
  field_pairs = {
    'last_modification' => 'canonical_last_modification',
    'last_real_test' => 'last_real_test',
    'terminal' => 'canonical_terminal_boundary'
  }
  step_matches = field_pairs.to_h do |review_key, reference_key|
    left = review[review_key]
    right = reference[reference_key]
    match = if left.nil? || right.nil?
              left.nil? && right.nil?
            else
              left['event_id'] == right['event_id'] && left['ordinal'] == right['ordinal']
            end
    [review_key, match]
  end
  {
    'blind_package_id' => blind_id, 'reference_label' => reference['label'],
    'independent_label' => review['label'], 'label_match' => reference['label'] == review['label'],
    'step_matches' => step_matches, 'joint_step_match' => step_matches.values.all?,
    'reference_execution_outcome' => reference['execution_outcome'],
    'independent_execution_outcome' => review['execution_outcome'],
    'execution_outcome_match' => reference['execution_outcome'] == review['execution_outcome'],
    'independent_uncertainties' => review['uncertainties'], 'shard' => review['shard']
  }
end
disagreements = comparisons.reject { |row| row['label_match'] && row['joint_step_match'] && row['execution_outcome_match'] }
summary = {
  'schema_version' => 'indexed_local_proof_native_review_agreement_v6',
  'review_status' => 'COMPLETE_MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD',
  'human_gold' => false, 'external_model_or_cloud_calls' => 0,
  'full_48_native_cases_individually_reviewed' => true,
  'review_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'last_real_test_reference_field' => 'adjudicated_top_level_last_real_test',
  'disputed_definition' => 'label or any canonical step or execution_outcome disagreement',
  'candidate_freeze_verified_before_reference_read' => true,
  'candidate_freeze_sha256' => Digest::SHA256.file(freeze_path).hexdigest,
  'reference_sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'shard_sha256' => shard_hashes, 'cases' => comparisons.length,
  'label_agreement' => comparisons.count { |row| row['label_match'] }.to_f / comparisons.length,
  'joint_step_exact_rate' => comparisons.count { |row| row['joint_step_match'] }.to_f / comparisons.length,
  'joint_label_and_step_agreement' => comparisons.count { |row| row['label_match'] && row['joint_step_match'] }.to_f / comparisons.length,
  'execution_outcome_agreement' => comparisons.count { |row| row['execution_outcome_match'] }.to_f / comparisons.length,
  'joint_label_step_outcome_agreement' => comparisons.count { |row| row['label_match'] && row['joint_step_match'] && row['execution_outcome_match'] }.to_f / comparisons.length,
  'label_mismatch_count' => comparisons.count { |row| !row['label_match'] },
  'step_mismatch_count' => comparisons.count { |row| !row['joint_step_match'] },
  'execution_outcome_mismatch_count' => comparisons.count { |row| !row['execution_outcome_match'] },
  'disputed_package_ids' => disagreements.map { |row| row['blind_package_id'] }.sort,
  'disagreements' => disagreements,
  'reference_labels_changed_by_comparator' => false,
  'disagreements_removed_from_primary_denominator' => false,
  'official_results_read' => false, 'icml_ready' => false
}
path = File.join(root, 'results', "native_review_agreement_v6_#{model}.json")
raise 'native review agreement already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ cases: 48, label_agreement: summary['label_agreement'], joint_step_exact_rate: summary['joint_step_exact_rate'], disputed: disagreements.length })
