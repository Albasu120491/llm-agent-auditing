#!/usr/bin/env ruby
# frozen_string_literal: true

require 'json'
require 'digest'

abort 'usage: v_enriched_v1_design.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
previous = JSON.parse(File.binread(File.join(project, '19_stratified_design', 'protocol', 'candidate_pool.json')))
previous_instances = previous['selected_instances']
abort 'previous pool size mismatch' unless previous_instances.length == 192
old_sample = JSON.parse(File.binread(File.join(project, '15_icml_completion', 'external', 'protocol', 'prospective_sample_manifest.json')))
old16 = JSON.parse(File.binread(File.join(project, '16_reference_development', 'protocol', 'development_sample.json')))
legacy = JSON.parse(File.binread(File.join(project, '15_icml_completion', 'external', 'protocol', 'legacy_exclusions.json')))
excluded = (old_sample['packages'].map { |row| row['instance_id'] } + old16['instances'].map { |row| row['instance_id'] } + legacy['union_instance_ids']).uniq
remaining = old_sample.dig('instance_sampling', 'eligible_instance_ids') - excluded
abort 'full frame mismatch' unless remaining.length == 349
selected = remaining - previous_instances
abort 'extension size mismatch' unless selected.length == 157 && (selected & previous_instances).empty?
seed = 'semantic-v1-stratified-design-20261126'
runs = { 'R1' => '20240620_sweagent_claude3.5sonnet', 'R2' => '20241029_OpenHands-CodeAct-2.1-sonnet-20241022' }
packages = selected.flat_map do |instance|
  runs.map do |pool, run_id|
    key = Digest::SHA256.hexdigest("#{seed}|#{run_id}|#{instance}")
    {
      'package_id' => "strat_#{key[0, 24]}", 'package_key_sha256' => key,
      'pool_id' => pool, 'run_id' => run_id, 'instance_id' => instance,
      'repository' => instance.split('__').first,
      'candidate_inclusion_probability' => { 'numerator' => 1, 'denominator' => 1, 'ratio' => '1/1' }
    }
  end
end
actions = packages.flat_map do |package|
  instance = package['instance_id']
  run_id = package['run_id']
  suffix = package['pool_id'] == 'R1' ? '.traj' : '.json'
  {
    'trajectory' => ["https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/trajs/#{instance}#{suffix}", "#{instance}#{suffix}"],
    'patch' => ["https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/patch.diff", 'patch.diff'],
    'report' => ["https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/report.json", 'report.json'],
    'test_output' => ["https://swe-bench-submissions.s3.amazonaws.com/verified/#{run_id}/logs/#{instance}/test_output.txt", 'test_output.txt']
  }.map do |role, (uri, filename)|
    {
      'package_id' => package['package_id'], 'pool_id' => package['pool_id'],
      'run_id' => run_id, 'instance_id' => instance, 'role' => role, 'uri' => uri,
      'relative_destination' => "#{run_id}/#{instance}/#{role}/#{filename}",
      'actions' => ['HEAD', 'GET_IF_EXISTS'], 'required_for_sample_retention' => false
    }
  end
end
pool_path = File.join(root, 'protocol', 'candidate_pool.json')
plan_path = File.join(root, 'protocol', 'acquisition_plan.json')
File.write(pool_path, JSON.pretty_generate({ 'schema_version' => 'v_enriched_candidate_pool_v1', 'remaining_instances' => selected, 'packages' => packages }) + "\n")
File.write(plan_path, JSON.pretty_generate({ 'schema_version' => 'v_enriched_acquisition_plan_v1', 'action_count' => actions.length, 'actions' => actions }) + "\n")
freeze = {
  'schema_version' => 'v_enriched_design_freeze_v1',
  'status' => 'EXTENSION_POOL_FROZEN_BEFORE_ASSET_DOWNLOAD_AND_LABELS',
  'candidate_pool_sha256' => Digest::SHA256.file(pool_path).hexdigest,
  'acquisition_plan_sha256' => Digest::SHA256.file(plan_path).hexdigest,
  'analysis_plan_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'analysis_plan.md')).hexdigest,
  'source_script_sha256' => Digest::SHA256.file(File.join(project, '03_实验代码', 'v_enriched_v1_design.rb')).hexdigest,
  'previous_candidate_instances' => 192,
  'extension_instances' => 157,
  'combined_candidate_instances' => 349,
  'combined_candidate_packages' => 698,
  'candidate_stage_inclusion_probability' => 1.0,
  'selection_formula' => 'w_L=N_L/36, conditional on all 349 instances and class quotas',
  'actual_sample_selected' => false,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'design_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ extension_instances: 157, packages: packages.length, actions: actions.length, candidate_pool_sha256: freeze['candidate_pool_sha256'], acquisition_plan_sha256: freeze['acquisition_plan_sha256'] })
