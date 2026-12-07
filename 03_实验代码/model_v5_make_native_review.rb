#!/usr/bin/env ruby
# frozen_string_literal: true

# Build label-free native-review work shards with no model-output access.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v5_make_native_review.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '21_model_development')
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v5.json')))
records = manifest['records'].map do |record|
  blind_id = record['blind_package_id']
  public_input = JSON.parse(File.binread(File.join(root, 'inputs_v5', record['public_input_path'])))
  filename = "#{record['instance_id']}#{record['pool_id'] == 'R1' ? '.traj' : '.json'}"
  candidates = [
    File.join(project, '19_stratified_design', 'assets', 'downloads', record['run_id'], record['instance_id'], 'trajectory', filename),
    File.join(project, '20_v_enriched_extension', 'assets', 'downloads', record['run_id'], record['instance_id'], 'trajectory', filename)
  ]
  trajectory = candidates.find { |path| File.file?(path) && !File.symlink?(path) }
  raise "native trajectory missing for #{blind_id}" unless trajectory
  raise "native hash mismatch for #{blind_id}" unless Digest::SHA256.file(trajectory).hexdigest == public_input['trajectory_sha256']
  patch = File.join(File.dirname(File.dirname(trajectory)), 'patch', 'patch.diff')
  {
    'blind_package_id' => blind_id, 'pool_id' => record['pool_id'],
    'trajectory_path' => trajectory, 'trajectory_sha256' => public_input['trajectory_sha256'],
    'patch_path_for_file_role_only' => File.file?(patch) ? patch : nil,
    'patch_sha256' => File.file?(patch) ? Digest::SHA256.file(patch).hexdigest : nil
  }
end
records.sort_by! { |record| [Digest::SHA256.hexdigest("independent-native-review-v5|#{record['blind_package_id']}"), record['blind_package_id']] }
records.each_with_index { |record, index| record['shard'] = index % 8 }
output_dir = File.join(root, 'independent_native_review')
FileUtils.mkdir_p(output_dir)
manifest_path = File.join(output_dir, 'review_manifest.json')
raise 'review manifest already exists' if File.exist?(manifest_path)
File.write(manifest_path, JSON.pretty_generate({
  'schema_version' => 'model_development_independent_native_review_manifest_v5',
  'records' => records, 'shards' => 8,
  'reference_labels_in_manifest' => false, 'model_outputs_in_manifest' => false,
  'semantic_adjudicator_code_in_manifest' => false,
  'review_status' => 'MODEL_ASSISTED_INDEPENDENT_REVIEW_NOT_HUMAN_GOLD',
  'icml_ready' => false
}) + "\n")
puts JSON.generate({ records: records.length, shards: 8, manifest: manifest_path })
