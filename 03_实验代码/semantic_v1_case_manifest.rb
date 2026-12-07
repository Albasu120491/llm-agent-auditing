#!/usr/bin/env ruby
# frozen_string_literal: true

require 'json'
require 'digest'

abort 'usage: semantic_v1_case_manifest.rb PROJECT_ROOT' unless ARGV.length == 1
project = File.expand_path(ARGV[0])
old_root = File.join(project, '17_canonical_reference')
root = File.join(project, '18_semantic_adjudication')
reference_path = File.join(old_root, 'results', 'canonical_reference_records.jsonl')
input_path = File.join(old_root, 'protocol', 'input_manifest.json')
records = File.foreach(reference_path).map { |line| JSON.parse(line) }
input = JSON.parse(File.binread(input_path))
paths = input['entries'].to_h { |row| [row['package_id'], row] }
cases = []
records.each do |record|
  roles = []
  roles << 'LABEL' unless record['label_agreement']
  roles << 'LAST_REAL_TEST' if record['disagreement_types'].include?('last_real_test')
  roles.each do |role|
    abort 'modification/terminal disagreement in adjudication subset' unless record.dig('canonical_last_modification', 'event_id') == record.dig('validator_last_modification', 'event_id') && record.dig('canonical_terminal_boundary', 'event_id') == record.dig('validator_terminal_boundary', 'event_id')
    source = paths.fetch(record['package_id'])
    cases.append({
      'case_id' => "#{role.downcase}_#{record['package_id']}",
      'role' => role, 'package_id' => record['package_id'], 'pool_id' => record['pool_id'],
      'run_id' => record['run_id'], 'instance_id' => record['instance_id'],
      'repository' => record['repository'], 'trajectory_path' => source['path'],
      'trajectory_sha256' => source['sha256'],
      'canonical_label' => record['canonical_label'], 'validator_label' => record['validator_label'],
      'canonical_last_modification' => record['canonical_last_modification'],
      'validator_last_modification' => record['validator_last_modification'],
      'canonical_last_real_test' => record['canonical_last_real_test'],
      'validator_last_real_test' => record['validator_last_real_test'],
      'canonical_terminal_boundary' => record['canonical_terminal_boundary'],
      'validator_terminal_boundary' => record['validator_terminal_boundary']
    })
  end
end
abort 'case count mismatch' unless cases.count { |row| row['role'] == 'LABEL' } == 3 && cases.count { |row| row['role'] == 'LAST_REAL_TEST' } == 11 && cases.map { |row| row['package_id'] }.uniq.length == 12
cases.each { |row| abort 'trajectory hash changed' unless Digest::SHA256.file(row['trajectory_path']).hexdigest == row['trajectory_sha256'] }
manifest_path = File.join(root, 'protocol', 'case_manifest.json')
File.write(manifest_path, JSON.pretty_generate({ 'schema_version' => 'semantic_adjudication_cases_v1', 'unique_packages' => 12, 'role_count' => 14, 'cases' => cases }) + "\n")
freeze = {
  'schema_version' => 'semantic_adjudication_case_freeze_v1',
  'case_manifest_sha256' => Digest::SHA256.file(manifest_path).hexdigest,
  'analysis_plan_sha256' => Digest::SHA256.file(File.join(root, 'protocol', 'analysis_plan.md')).hexdigest,
  'source_reference_sha256' => Digest::SHA256.file(reference_path).hexdigest,
  'input_manifest_sha256' => Digest::SHA256.file(input_path).hexdigest,
  'source_script_sha256' => Digest::SHA256.file(File.join(project, '03_实验代码', 'semantic_v1_case_manifest.rb')).hexdigest,
  'official_assets_read' => false, 'model_calls' => 0, 'icml_ready' => false
}
File.write(File.join(root, 'protocol', 'case_freeze.json'), JSON.pretty_generate(freeze) + "\n")
puts JSON.generate({ unique_packages: 12, roles: cases.group_by { |row| row['role'] }.transform_values(&:length), case_manifest_sha256: freeze['case_manifest_sha256'] })
