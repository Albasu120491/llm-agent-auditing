#!/usr/bin/env ruby
# frozen_string_literal: true

# Repair only failed or unexecuted grid schemas containing an invalid empty enum.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_repair_grid_empty_schemas.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
records = []
Dir.glob(File.join(root, 'work', 'chunks_v5', '**', 'chunk_*.json')).sort.each do |work_path|
  work = JSON.parse(File.binread(work_path))
  next unless JSON.generate(work['response_format']).include?('"enum":[]')

  blind_id = work['blind_package_id']
  name = File.basename(work_path)
  response_path = File.join(root, 'results', 'responses', model, 'chunks_v5', blind_id, name)
  if File.file?(response_path) && JSON.parse(File.binread(response_path))['status'] == 'ok'
    records << { 'path' => work_path, 'status' => 'VALID_WITH_LEGACY_SCHEMA_UNCHANGED' }
    next
  end
  source_sha256 = Digest::SHA256.file(work_path).hexdigest
  backup_path = File.join(root, 'work', 'chunks_v5_pre_emptyfix', blind_id, name)
  raise "backup already exists: #{backup_path}" if File.exist?(backup_path)
  FileUtils.mkdir_p(File.dirname(backup_path))
  File.binwrite(backup_path, File.binread(work_path))
  chunk_path = File.join(root, 'inputs_v5', 'public', blind_id, 'chunks', name)
  chunk = JSON.parse(File.binread(chunk_path))
  visible = work['event_ordinals'].select { |event_id, _| chunk['text'].include?("\"event_id\":\"#{event_id}\"") }
  format = ModelV5.chunk_response_format(work['chunk_sequence'], work['chunk_sha256'], visible)
  raise 'empty enum remains' if JSON.generate(format).include?('"enum":[]')
  work['response_format'] = format
  work['response_format_sha256'] = Digest::SHA256.hexdigest(JSON.generate(format))
  work['amended_from_work_sha256'] = source_sha256
  work['amendment_reason'] = 'Remove empty enum from maxItems=0 continuation-chunk arrays; accepted JSON semantics unchanged'
  temporary = "#{work_path}.tmp"
  File.write(temporary, JSON.pretty_generate(work) + "\n")
  File.rename(temporary, work_path)
  failed_preserved = nil
  if File.file?(response_path)
    failed_preserved = File.join(root, 'results', 'provider_failures_v5', model, 'chunks_v5', blind_id, name)
    raise "failed response backup exists: #{failed_preserved}" if File.exist?(failed_preserved)
    FileUtils.mkdir_p(File.dirname(failed_preserved))
    File.rename(response_path, failed_preserved)
  end
  records << {
    'blind_package_id' => blind_id, 'chunk_sequence' => work['chunk_sequence'],
    'status' => 'AMENDED_FAILED_OR_UNEXECUTED_WORK',
    'source_work_sha256' => source_sha256,
    'amended_work_sha256' => Digest::SHA256.file(work_path).hexdigest,
    'failed_response_preserved_at' => failed_preserved,
    'failed_response_sha256' => failed_preserved && Digest::SHA256.file(failed_preserved).hexdigest,
    'model_calls_by_amender' => 0
  }
end
ledger = {
  'schema_version' => 'model_development_grid_empty_schema_amendment_v5', 'model' => model,
  'records' => records,
  'amended_count' => records.count { |row| row['status'] == 'AMENDED_FAILED_OR_UNEXECUTED_WORK' },
  'valid_legacy_unchanged_count' => records.count { |row| row['status'] == 'VALID_WITH_LEGACY_SCHEMA_UNCHANGED' },
  'successful_work_or_response_modified' => false,
  'accepted_json_semantics_changed' => false,
  'runner_paused_before_amendment' => true,
  'icml_ready' => false
}
path = File.join(root, 'results', "grid_empty_schema_amendment_v5_#{model}.json")
raise 'amendment ledger already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(ledger) + "\n")
puts JSON.generate({ amended: ledger['amended_count'], valid_legacy_unchanged: ledger['valid_legacy_unchanged_count'] })
