#!/usr/bin/env ruby
# frozen_string_literal: true

# Preserve a failed v5 work/response and amend only empty-array schema encoding.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_repair_empty_schema.rb PROJECT_ROOT MODEL BLIND_PACKAGE_ID' unless ARGV.length == 3
project, model, blind_id = ARGV
root = File.join(project, '21_model_development')
source_path = File.join(root, 'work', 'long_synthesis_v5', model, blind_id, 'local.json')
work = JSON.parse(File.binread(source_path))
prompt = work['prompt']
prompt_sha256 = work['prompt_sha256']
source_sha256 = Digest::SHA256.file(source_path).hexdigest
work['response_format'] = ModelV5.synthesis_response_format('local', work['candidates'])
work['response_format_sha256'] = Digest::SHA256.hexdigest(JSON.generate(work['response_format']))
work['amended_from_work_sha256'] = source_sha256
work['amendment_reason'] = 'Remove empty enum from maxItems=0 arrays; accepted JSON semantics unchanged'
raise 'prompt changed by schema amendment' unless work['prompt'] == prompt && work['prompt_sha256'] == prompt_sha256
raise 'empty enum remains' if JSON.generate(work['response_format']).include?('"enum":[]')
output_path = File.join(root, 'work', 'long_synthesis_v5_emptyfix', model, blind_id, 'local.json')
raise "refusing to overwrite amended work: #{output_path}" if File.exist?(output_path)
FileUtils.mkdir_p(File.dirname(output_path))
File.write(output_path, JSON.pretty_generate(work) + "\n")
failed_response = File.join(root, 'results', 'responses', model, 'long_synthesis_v5', blind_id, 'local.json')
ledger = {
  'schema_version' => 'model_development_empty_schema_amendment_v5',
  'blind_package_id' => blind_id, 'model' => model,
  'source_work_sha256' => source_sha256,
  'amended_work_sha256' => Digest::SHA256.file(output_path).hexdigest,
  'source_failed_response_sha256' => File.file?(failed_response) ? Digest::SHA256.file(failed_response).hexdigest : nil,
  'source_failed_response_preserved' => true,
  'accepted_json_semantics_changed' => false,
  'model_calls_by_amender' => 0, 'icml_ready' => false
}
File.write(File.join(root, 'results', "empty_schema_amendment_v5_#{model}_#{blind_id}.json"), JSON.pretty_generate(ledger) + "\n")
puts JSON.generate({ status: 'AMENDED_WORK_READY', work: output_path, response_format_sha256: work['response_format_sha256'] })
