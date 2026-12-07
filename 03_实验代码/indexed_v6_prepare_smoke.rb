#!/usr/bin/env ruby
# frozen_string_literal: true

# Select three engineering smoke packages using public metadata only.
require 'json'
require 'digest'
require_relative 'indexed_v6_common'

abort 'usage: indexed_v6_prepare_smoke.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '22_indexed_local_proof')
manifest_path = File.join(root, 'protocol', 'input_manifest_v6.json')
manifest = JSON.parse(File.binread(manifest_path))
records = manifest['records']
selected = []
%w[R1 R2].each do |pool|
  selected << records.select { |row| row['pool_id'] == pool }.max_by { |row| [row['public_input_bytes'], Digest::SHA256.hexdigest("v6-smoke|#{row['blind_package_id']}")] }
end
ineligible = records.reject { |row| row['public_proof_eligible'] || selected.include?(row) }.max_by { |row| [row['public_input_bytes'], Digest::SHA256.hexdigest("v6-smoke-ineligible|#{row['blind_package_id']}")] }
selected << ineligible if ineligible
if selected.length < 3
  remaining = records.reject { |row| selected.include?(row) }
  selected << remaining.max_by { |row| [row['public_input_bytes'], Digest::SHA256.hexdigest("v6-smoke-fill|#{row['blind_package_id']}")] }
end
raise 'smoke selection must contain three unique packages' unless selected.length == 3 && selected.map { |row| row['blind_package_id'] }.uniq.length == 3
work_list = selected.flat_map { |row| ["#{row['blind_package_id']}/direct.json", "#{row['blind_package_id']}/local.json"] }
result = {
  'schema_version' => 'indexed_local_proof_smoke_manifest_v6',
  'protocol_revision' => 'v6.1-pre-execution-public-evidence-repair',
  'selection_uses_reference_labels' => false,
  'selection_rule' => 'largest public R1, largest public R2, largest public-proof-ineligible; deterministic hash tie breaks',
  'packages' => selected.map do |row|
    row.slice('blind_package_id', 'pool_id', 'public_input_bytes', 'public_proof_eligible', 'public_input_sha256', 'candidate_count')
  end,
  'work_list' => work_list,
  'planned_calls' => work_list.length,
  'input_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'icml_ready' => false
}
path = File.join(root, 'protocol', 'smoke_manifest_v6.json')
raise 'smoke manifest already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(result) + "\n")
File.write(File.join(root, 'protocol', 'smoke_work_list_v6.json'), JSON.pretty_generate(work_list) + "\n")
puts JSON.generate({ packages: selected.map { |row| row['blind_package_id'] }, planned_calls: work_list.length })
