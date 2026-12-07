#!/usr/bin/env ruby
# frozen_string_literal: true

# Build stratified input grid, canonicalize A, and run independent B validator.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'canonical_v2_extract'
require_relative 'canonical_v2_validate'

abort 'usage: v_enriched_v1_canonicalize.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
pool = JSON.parse(File.binread(File.join(root, 'protocol', 'candidate_pool.json')))
FileUtils.mkdir_p(File.join(root, 'results', 'missing_placeholders'))
entries = pool['packages'].map do |package|
  suffix = package['pool_id'] == 'R1' ? '.traj' : '.json'
  path = File.join(root, 'assets', 'downloads', package['run_id'], package['instance_id'], 'trajectory', "#{package['instance_id']}#{suffix}")
  missing = !File.file?(path) || File.symlink?(path)
  if missing
    path = File.join(root, 'results', 'missing_placeholders', "#{package['package_id']}#{suffix}")
    placeholder = package['pool_id'] == 'R1' ? { 'trajectory' => [] } : []
    File.write(path, JSON.generate(placeholder))
  end
  package.merge({
    'path' => path, 'bytes' => File.size(path), 'sha256' => Digest::SHA256.file(path).hexdigest,
    'acquisition_missing' => missing,
    'synthetic_missing_placeholder' => missing ? 'EMPTY_PLACEHOLDER_NOT_EVIDENCE' : nil
  })
end
abort 'candidate grid mismatch' unless entries.length == 314
File.write(File.join(root, 'protocol', 'input_manifest.json'), JSON.pretty_generate({ 'schema_version' => 'canonical_reference_input_v2', 'entries' => entries }) + "\n")
FileUtils.cp(File.join(project, '17_canonical_reference', 'protocol', 'canonical_event_schema.json'), File.join(root, 'protocol', 'canonical_event_schema.json'))
records = entries.map do |entry|
  if entry['acquisition_missing']
    record = CanonicalV2.blank_record(entry, entry['sha256'])
    record['coverage_complete'] = false
    record['error_reasons'] << 'ACQUISITION_MISSING'
    record
  else
    entry['pool_id'] == 'R1' ? CanonicalV2.parse_r1(entry, entry['path']) : CanonicalV2.parse_r2(entry, entry['path'])
  end
end
File.open(File.join(root, 'results', 'canonical_records.jsonl'), 'w') do |io|
  records.each { |record| io.write(JSON.generate(record) + "\n") }
end
summary = {
  'schema_version' => 'canonical_reference_event_v2', 'parser' => 'A_CANONICAL_V2',
  'records' => records.length,
  'label_counts' => records.group_by { |row| row['label'] }.transform_values(&:length),
  'coverage_complete' => records.count { |row| row['coverage_complete'] },
  'acquisition_missing' => entries.count { |row| row['acquisition_missing'] },
  'official_assets_read' => false, 'old_labels_read' => false, 'model_calls' => 0, 'icml_ready' => false
}
File.write(File.join(root, 'results', 'canonical_summary.json'), JSON.pretty_generate(summary) + "\n")
runner = CanonicalV2Validator::Runner.new(project)
runner.instance_variable_set(:@protocol_dir, File.join(root, 'protocol'))
runner.instance_variable_set(:@results_dir, File.join(root, 'results'))
validator_summary = runner.run
puts JSON.generate({ canonical: summary, validator: validator_summary })
