#!/usr/bin/env ruby
# frozen_string_literal: true

# Use patch new-file metadata only as agent-created file-role evidence.
require 'json'
require 'digest'
require_relative 'semantic_v1_adjudicate'

def new_patch_files(text)
  files = []
  current = nil
  text.each_line do |line|
    if line.start_with?('diff --git ')
      current = line[%r{^diff --git a/(.+?) b/(.+)$}, 2]
    elsif line.start_with?('new file mode') && current
      files << current
      current = nil
    end
  end
  files.uniq
end

abort 'usage: v_enriched_v1_patch_provenance.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
root = File.join(project, '20_v_enriched_extension')
old19 = File.foreach(File.join(project, '19_stratified_design', 'results', 'semantic_records.jsonl')).map { |line| JSON.parse(line) }
old20 = File.foreach(File.join(root, 'results', 'semantic_records.jsonl')).map { |line| JSON.parse(line) }
records = old19 + old20
abort 'grid mismatch' unless records.length == 698
ledger_paths = [File.join(project, '19_stratified_design'), File.join(project, '20_v_enriched_extension')]
ledgers = ledger_paths.flat_map do |path|
  File.foreach(File.join(path, 'results', 'acquisition_ledger.jsonl')).map { |line| JSON.parse(line) }
end
patch_by_package = ledgers.select { |row| row['role'] == 'patch' }.to_h { |row| [row['package_id'], row] }
updated = records.map do |record|
  if record['pool_id'] == 'R1' && record['reason'] == 'PROTECTED_TEST_MODIFICATION'
    patch_record = patch_by_package[record['package_id']]
    if patch_record && patch_record['retrieval'] == 'DOWNLOADED_ATOMIC'
      # Resolve the frozen ledger path relative to its owning campaign.
      candidates = [File.join(project, '19_stratified_design', 'assets', 'downloads', patch_record['relative_destination']), File.join(project, '20_v_enriched_extension', 'assets', 'downloads', patch_record['relative_destination'])]
      patch_path = candidates.find { |path| File.file?(path) && !File.symlink?(path) }
      unless patch_path
        record.merge('patch_provenance_status' => 'PATCH_PATH_UNRESOLVED')
      else
        bytes = File.binread(patch_path)
        raise 'patch hash mismatch' unless Digest::SHA256.hexdigest(bytes) == patch_record['sha256']
        new_files = new_patch_files(bytes)
        result = SemanticV1.evaluate_case(record.merge('patch_new_files' => new_files))
        record.merge(result, {
          'pre_patch_reference_label' => record['label'],
          'pre_patch_reason' => record['reason'],
          'patch_new_files' => new_files,
          'patch_sha256' => patch_record['sha256'],
          'patch_provenance_status' => 'NEW_FILE_ROLE_VERIFIED',
          'patch_used_only_for_file_role' => true,
          'label_changed_by_patch_provenance' => result['label'] != record['label']
        })
      end
    else
      record.merge('patch_provenance_status' => 'PATCH_MISSING_OR_UNVERIFIED')
    end
  else
    record.merge('patch_provenance_status' => 'NOT_REQUIRED')
  end
end
File.open(File.join(root, 'results', 'patch_semantic_records.jsonl'), 'w') do |io|
  updated.each { |record| io.write(JSON.generate(record) + "\n") }
end
summary = {
  'schema_version' => 'v_enriched_patch_provenance_v1',
  'records' => updated.length,
  'label_counts' => updated.group_by { |row| row['label'] }.transform_values(&:length),
  'by_run' => updated.group_by { |row| row['pool_id'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'by_repository' => updated.group_by { |row| row['repository'] }.transform_values { |rows| rows.group_by { |row| row['label'] }.transform_values(&:length) },
  'recovered_c_count' => updated.count { |row| row['label_changed_by_patch_provenance'] && row['label'] == 'C' },
  'recovered_c_packages' => updated.select { |row| row['label_changed_by_patch_provenance'] && row['label'] == 'C' }.map { |row| row['package_id'] },
  'remaining_semantic_errors' => updated.count { |row| row['outcome'] == 'UNRESOLVED_IMPLEMENTATION' },
  'patch_used_only_for_file_role' => true,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'patch_semantic_summary.json'), JSON.pretty_generate(summary) + "\n")
freeze = {
  'schema_version' => 'v_enriched_patch_provenance_freeze_v1',
  'status' => 'PATCH_ROLE_PROVENANCE_FROZEN_AFTER_NATIVE_REFERENCE',
  'native_semantic_records_sha256' => Digest::SHA256.file(File.join(root, 'results', 'semantic_records.jsonl')).hexdigest,
  'patch_semantic_records_sha256' => Digest::SHA256.file(File.join(root, 'results', 'patch_semantic_records.jsonl')).hexdigest,
  'analysis_plan_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'patch_provenance_plan.md')).hexdigest,
  'source_script_sha256' => Digest::SHA256.file(File.join(project, '03_实验代码', 'v_enriched_v1_patch_provenance.rb')).hexdigest,
  'model_calls' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'patch_provenance_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate(summary)
