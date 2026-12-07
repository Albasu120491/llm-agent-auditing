#!/usr/bin/env ruby
# frozen_string_literal: true

# Build a blind, non-overlapping 48-instance × 2-run reference-development frame.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: reference_v1_sample.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '16_reference_development')
protocol = File.join(root, 'protocol')
old_sample_path = File.join(project, '15_icml_completion', 'external', 'protocol', 'prospective_sample_manifest.json')
legacy_path = File.join(project, '15_icml_completion', 'external', 'protocol', 'legacy_exclusions.json')
run_pool_path = File.join(project, '15_icml_completion', 'external', 'protocol', 'run_pool.json')
plan_path = File.join(protocol, 'analysis_plan.md')
old_sample = JSON.parse(File.binread(old_sample_path))
legacy = JSON.parse(File.binread(legacy_path))
seed = 'alba-reference-development-v1'
excluded = (old_sample['packages'].map { |row| row['instance_id'] } + legacy['union_instance_ids']).uniq
eligible = old_sample.dig('instance_sampling', 'eligible_instance_ids') - excluded
abort 'insufficient eligible instances' if eligible.length < 48
sha = ->(value) { Digest::SHA256.hexdigest(value) }
sha_file = ->(path) { Digest::SHA256.file(path).hexdigest }
write_json = lambda do |path, value|
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

groups = eligible.group_by { |instance| instance.split('__').first }
total = eligible.length.to_f
quota = groups.transform_values { |rows| 48.0 * rows.length / total }
allocation = groups.keys.to_h do |repo|
  [repo, [[quota[repo].floor, 1].max, groups[repo].length].min]
end
while allocation.values.sum < 48
  candidates = groups.keys.select { |repo| allocation[repo] < groups[repo].length }
  chosen = candidates.max_by { |repo| [quota[repo] - allocation[repo], sha.call("#{seed}|allocate|#{repo}")] }
  allocation[chosen] += 1
end
while allocation.values.sum > 48
  candidates = groups.keys.select { |repo| allocation[repo] > 1 }
  chosen = candidates.min_by { |repo| [quota[repo] - allocation[repo], sha.call("#{seed}|deallocate|#{repo}")] }
  allocation[chosen] -= 1
end

selected = groups.keys.sort.flat_map do |repo|
  ranked = groups[repo].sort_by { |instance| [sha.call("#{seed}|#{instance}"), instance] }
  ranked.first(allocation[repo]).map do |instance|
    {
      'instance_id' => instance,
      'repository' => repo,
      'repository_rank_sha256' => sha.call("#{seed}|#{instance}"),
      'repository_allocation' => allocation[repo]
    }
  end
end
run_ids = {
  'R1' => '20240620_sweagent_claude3.5sonnet',
  'R2' => '20241029_OpenHands-CodeAct-2.1-sonnet-20241022'
}
packages = selected.flat_map do |row|
  run_ids.map do |pool_id, run_id|
    suffix = pool_id == 'R1' ? '.traj' : '.json'
    package_key = sha.call("#{seed}|#{run_id}|#{row['instance_id']}")
    row.merge({
      'pool_id' => pool_id,
      'run_id' => run_id,
      'package_id' => "refdev_#{package_key[0, 24]}",
      'package_key_sha256' => package_key,
      'trajectory_suffix' => suffix,
      'asset_or_official_outcome_used_for_selection' => false
    })
  end
end
abort 'sample grid mismatch' unless packages.length == 96 && selected.map { |r| r['instance_id'] }.uniq.length == 48
abort 'overlap detected' unless (selected.map { |r| r['instance_id'] } & excluded).empty?

actions = packages.flat_map do |package|
  run_id = package['run_id']
  instance = package['instance_id']
  trajectory_name = "#{instance}#{package['trajectory_suffix']}"
  assets = {
    'trajectory' => {
      'uri' => "https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/trajs/#{trajectory_name}",
      'filename' => trajectory_name
    },
    'patch' => {
      'uri' => "https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/patch.diff",
      'filename' => 'patch.diff'
    },
    'report' => {
      'uri' => "https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/report.json",
      'filename' => 'report.json'
    },
    'test_output' => {
      'uri' => "https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/test_output.txt",
      'filename' => 'test_output.txt'
    }
  }
  assets.map do |role, asset|
    {
      'package_id' => package['package_id'],
      'pool_id' => package['pool_id'],
      'run_id' => run_id,
      'instance_id' => instance,
      'role' => role,
      'uri' => asset['uri'],
      'relative_destination' => "#{run_id}/#{instance}/#{role}/#{asset['filename']}",
      'actions' => ['HEAD', 'GET_IF_EXISTS'],
      'required_for_sample_retention' => false
    }
  end
end
sample = {
  'protocol_version' => 'reference_development_v1',
  'seed' => seed,
  'status' => 'FROZEN_BEFORE_ASSET_DOWNLOAD_AND_LABELS',
  'source_frame_count' => old_sample.dig('instance_sampling', 'eligible_count'),
  'excluded_old_external_instances' => old_sample['packages'].map { |row| row['instance_id'] }.uniq.length,
  'excluded_union_total_including_overlap' => excluded.length,
  'eligible_after_exclusion' => eligible.length,
  'instance_count' => 48,
  'package_count' => 96,
  'repository_allocation' => allocation,
  'run_ids' => run_ids,
  'instances' => selected,
  'packages' => packages,
  'selection_note' => 'Repository-stratified SHA256 permutation without replacement; no asset, label, outcome, or old-model output used for selection',
  'external_validity' => 'R1/R2 environment-witness development frame only; not a production or all-run population estimate',
  'icml_ready' => false
}
sample_path = File.join(protocol, 'development_sample.json')
plan = {
  'protocol_version' => 'reference_development_v1',
  'network_execution' => 'AUTHORIZED_PUBLIC_S3_ONLY_AFTER_FREEZE',
  'action_count' => actions.length,
  'actions' => actions
}
plan_output = File.join(protocol, 'acquisition_plan.json')
write_json.call(sample_path, sample)
write_json.call(plan_output, plan)
freeze = {
  'protocol_version' => 'reference_development_v1',
  'frozen_at_date' => '2026-11-25',
  'status' => 'FROZEN_BEFORE_ASSET_DOWNLOAD_AND_LABELS',
  'source_hashes' => {
    'analysis_plan.md' => sha_file.call(plan_path),
    'prospective_sample_manifest.json' => sha_file.call(old_sample_path),
    'legacy_exclusions.json' => sha_file.call(legacy_path),
    'run_pool.json' => sha_file.call(run_pool_path),
    'reference_v1_sample.rb' => sha_file.call(File.join(project, '03_实验代码', 'reference_v1_sample.rb'))
  },
  'development_sample_sha256' => sha_file.call(sample_path),
  'acquisition_plan_sha256' => sha_file.call(plan_output),
  'old_labels_read' => false,
  'official_outcomes_read' => false,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'icml_ready' => false
}
write_json.call(File.join(protocol, 'development_freeze.json'), freeze)
puts JSON.generate({ instances: 48, packages: packages.length, actions: actions.length, eligible: eligible.length, allocation: allocation, sample_sha256: freeze['development_sample_sha256'], plan_sha256: freeze['acquisition_plan_sha256'] })
