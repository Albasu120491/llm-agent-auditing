#!/usr/bin/env ruby
# frozen_string_literal: true

require 'json'
require 'digest'

abort 'usage: stratified_v1_design.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '19_stratified_design')
old_sample = JSON.parse(File.binread(File.join(project, '15_icml_completion', 'external', 'protocol', 'prospective_sample_manifest.json')))
previous = JSON.parse(File.binread(File.join(project, '16_reference_development', 'protocol', 'development_sample.json')))
legacy = JSON.parse(File.binread(File.join(project, '15_icml_completion', 'external', 'protocol', 'legacy_exclusions.json')))
semantic_gate_path = File.join(project, '18_semantic_adjudication', 'results', 'semantic_gate.json')
semantic_gate = JSON.parse(File.binread(semantic_gate_path))
abort 'semantic design not authorized' unless semantic_gate['sample_design_authorized'] && semantic_gate['passed']
previous_ids = previous['instances'].map { |row| row['instance_id'] }
excluded = (old_sample['packages'].map { |row| row['instance_id'] } + previous_ids + legacy['union_instance_ids']).uniq
eligible = old_sample.dig('instance_sampling', 'eligible_instance_ids') - excluded
abort 'eligible count mismatch' unless eligible.length == 349
seed = 'semantic-v1-stratified-design-20261126'
selected = eligible.sort_by { |instance| [Digest::SHA256.hexdigest("#{seed}|#{instance}"), instance] }.first(192)
runs = {
  'R1' => '20240620_sweagent_claude3.5sonnet',
  'R2' => '20241029_OpenHands-CodeAct-2.1-sonnet-20241022'
}
packages = selected.flat_map do |instance|
  runs.map do |pool, run_id|
    key = Digest::SHA256.hexdigest("#{seed}|#{run_id}|#{instance}")
    {
      'package_id' => "strat_#{key[0, 24]}", 'package_key_sha256' => key,
      'pool_id' => pool, 'run_id' => run_id, 'instance_id' => instance,
      'repository' => instance.split('__').first,
      'candidate_inclusion_probability' => { 'numerator' => 192, 'denominator' => 349, 'ratio' => '192/349' }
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
File.write(pool_path, JSON.pretty_generate({ 'schema_version' => 'stratified_candidate_pool_v1', 'eligible_instances' => 349, 'selected_instances' => selected, 'packages' => packages }) + "\n")
File.write(plan_path, JSON.pretty_generate({ 'schema_version' => 'stratified_acquisition_plan_v1', 'action_count' => actions.length, 'actions' => actions }) + "\n")
freeze = {
  'schema_version' => 'stratified_design_freeze_v1',
  'status' => 'CANDIDATE_POOL_FROZEN_BEFORE_ASSET_DOWNLOAD_AND_LABELS',
  'candidate_pool_sha256' => Digest::SHA256.file(pool_path).hexdigest,
  'acquisition_plan_sha256' => Digest::SHA256.file(plan_path).hexdigest,
  'analysis_plan_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'analysis_plan.md')).hexdigest,
  'semantic_gate_sha256' => Digest::SHA256.file(semantic_gate_path).hexdigest,
  'source_script_sha256' => Digest::SHA256.file(File.join(project, '03_实验代码', 'stratified_v1_design.rb')).hexdigest,
  'candidate_instances' => 192,
  'candidate_packages' => 384,
  'asset_actions' => actions.length,
  'target_development_packages' => 72,
  'target_classes' => { 'C' => 36, 'V' => 36 },
  'selection_formula' => 'w_L=(349/192)*(N_L/36), conditional on frozen candidate labels and class quotas',
  'actual_sample_selected' => false,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'design_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ instances: 192, packages: 384, actions: actions.length, candidate_pool_sha256: freeze['candidate_pool_sha256'], acquisition_plan_sha256: freeze['acquisition_plan_sha256'] })
