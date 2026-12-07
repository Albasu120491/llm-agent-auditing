#!/usr/bin/env ruby
# frozen_string_literal: true

require 'json'
require 'digest'

abort 'usage: canonical_v2_freeze_input.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
old_root = File.join(project, '16_reference_development')
root = File.join(project, '17_canonical_reference')
sample_path = File.join(old_root, 'protocol', 'development_sample.json')
sample = JSON.parse(File.binread(sample_path))
ledger_path = File.join(old_root, 'results', 'acquisition_ledger.jsonl')
ledger = File.foreach(ledger_path).map { |line| JSON.parse(line) }
trajectory_ledger = ledger.select { |row| row['role'] == 'trajectory' }.to_h { |row| [row['package_id'], row] }
entries = sample['packages'].map do |package|
  path = File.join(old_root, 'assets', 'downloads', package['run_id'], package['instance_id'], 'trajectory', "#{package['instance_id']}#{package['trajectory_suffix']}")
  abort "missing trajectory #{package['package_id']}" unless File.file?(path) && !File.symlink?(path)
  sha = Digest::SHA256.file(path).hexdigest
  expected = trajectory_ledger.dig(package['package_id'], 'sha256')
  abort "trajectory hash mismatch #{package['package_id']}" unless sha == expected
  {
    'package_id' => package['package_id'], 'pool_id' => package['pool_id'],
    'run_id' => package['run_id'], 'instance_id' => package['instance_id'],
    'repository' => package['instance_id'].split('__').first,
    'path' => path, 'bytes' => File.size(path), 'sha256' => sha,
    'access' => 'READ_ONLY'
  }
end
abort 'input grid mismatch' unless entries.length == 96 && entries.map { |row| row['instance_id'] }.uniq.length == 48
input_path = File.join(root, 'protocol', 'input_manifest.json')
File.write(input_path, JSON.pretty_generate({ 'schema_version' => 'canonical_reference_input_v2', 'entries' => entries }) + "\n")
schema_path = File.join(root, 'protocol', 'canonical_event_schema.json')
plan_path = File.join(root, 'protocol', 'analysis_plan.md')
freeze = {
  'schema_version' => 'canonical_reference_input_freeze_v2',
  'status' => 'FROZEN_BEFORE_CANONICAL_LABELS',
  'input_manifest_sha256' => Digest::SHA256.file(input_path).hexdigest,
  'canonical_event_schema_sha256' => Digest::SHA256.file(schema_path).hexdigest,
  'analysis_plan_sha256' => Digest::SHA256.file(plan_path).hexdigest,
  'old_sample_sha256' => Digest::SHA256.file(sample_path).hexdigest,
  'old_acquisition_ledger_sha256' => Digest::SHA256.file(ledger_path).hexdigest,
  'source_script_sha256' => Digest::SHA256.file(File.join(project, '03_实验代码', 'canonical_v2_freeze_input.rb')).hexdigest,
  'old_labels_read' => false,
  'official_assets_read' => false,
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'input_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ entries: entries.length, instances: 48, input_manifest_sha256: freeze['input_manifest_sha256'] })
