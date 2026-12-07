#!/usr/bin/env ruby
# frozen_string_literal: true

# Build fresh48 native-review shards with exact native-reference instructions.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: indexed_v6_make_review.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '22_indexed_local_proof')
sample_path = File.join(root, 'protocol', 'fresh48_sample.json')
sample = JSON.parse(File.binread(sample_path))
records = sample['selected_packages'].map do |row|
  trajectory = row['trajectory_path']
  raise "native trajectory missing for #{row['blind_package_id']}" unless trajectory && File.file?(trajectory) && !File.symlink?(trajectory)
  raise "native hash mismatch for #{row['blind_package_id']}" unless Digest::SHA256.file(trajectory).hexdigest == row['trajectory_sha256']
  patch = File.join(File.dirname(File.dirname(trajectory)), 'patch', 'patch.diff')
  {
    'blind_package_id' => row['blind_package_id'], 'pool_id' => row['pool_id'],
    'trajectory_path' => trajectory, 'trajectory_sha256' => row['trajectory_sha256'],
    'patch_path_for_file_role_only' => File.file?(patch) ? patch : nil,
    'patch_sha256' => File.file?(patch) ? Digest::SHA256.file(patch).hexdigest : nil
  }
end
records.sort_by! { |row| [Digest::SHA256.hexdigest("indexed-v6-review|#{row['blind_package_id']}"), row['blind_package_id']] }
records.each_with_index { |row, index| row['shard'] = index % 8 }
out = File.join(root, 'independent_native_review')
FileUtils.mkdir_p(out)
path = File.join(out, 'review_manifest.json')
raise 'review manifest already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate({
  'schema_version' => 'indexed_local_proof_independent_native_review_manifest_v1',
  'records' => records, 'shards' => 8, 'cases_per_shard' => 6,
  'reference_labels_in_manifest' => false, 'model_outputs_in_manifest' => false,
  'semantic_adjudicator_code_in_manifest' => false,
  'native_reference_rules' => {
    'R1' => 'zero-based r1:step:N; explicit submit only; exit_cost is insufficient',
    'R2' => 'native tool event ID and ordinal=message_index*100+call_index; terminal exhaustion is exactly r2:terminal:exhaustion at document.length*100',
    'last_real_test' => 'decisive last real test after last modification and before terminal; null for V when no such test exists'
  },
  'review_status' => 'MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD',
  'icml_ready' => false
}) + "\n")
puts JSON.generate({ records: records.length, shards: 8, manifest: path })
