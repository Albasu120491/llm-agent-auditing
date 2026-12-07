#!/usr/bin/env ruby
# frozen_string_literal: true

# Merge valid localhost responses and retain incomplete outputs as scientific failures.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_merge_localhost.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
ledger_path = File.join(root, 'results', "cloudflare524_failures_v5_#{model}.json")
ledger = JSON.parse(File.binread(ledger_path))
validated = []
rejected = []
ledger['records'].each do |item|
  blind_id = item['blind_package_id']
  stage = item['stage']
  source_path = File.join(root, 'results', 'localhost_synthesis_v5_raw', blind_id, "#{stage}.json")
  work_path = File.join(root, 'work', 'grid_synthesis_v5', model, blind_id, "#{stage}.json")
  canonical_path = File.join(root, 'results', 'responses', model, 'grid_synthesis_v5', model, blind_id, "#{stage}.json")
  raise "localhost response missing: #{source_path}" unless File.file?(source_path)
  work = JSON.parse(File.binread(work_path))
  response = JSON.parse(File.binread(source_path))
  raise 'localhost transport identity mismatch' unless response['transport'] == 'localhost_no_cloudflare'
  raise 'localhost work hash mismatch' unless response['source_work_sha256'] == Digest::SHA256.file(work_path).hexdigest
  request = response['request'] || response['request_metadata']
  raise 'localhost prompt mismatch' unless request && request.dig('input', 'prompt') == work['prompt']
  ModelV5.verify_response_format!(request, work)
  begin
    ModelV5.verify_provider_completion!(response)
    status = response['status'] || response.dig('raw_response', 'status')
    raise 'localhost response not successful' unless status == 'ok'
    value = stage == 'direct' ? ModelV5.final_candidate(ModelV5.response_text(response)) : ModelV5.local_candidate(ModelV5.response_text(response))
    ModelV5.validate_synthesis_references!(value, work, stage)
    validated << {
      'blind_package_id' => blind_id, 'stage' => stage, 'response' => response,
      'source_path' => source_path, 'canonical_path' => canonical_path
    }
  rescue StandardError => error
    rejected << {
      'blind_package_id' => blind_id, 'stage' => stage,
      'localhost_source_sha256' => Digest::SHA256.file(source_path).hexdigest,
      'failure_class' => error.class.to_s, 'failure_reason' => error.message,
      'canonical_failure_preserved' => true
    }
  end
end
records = []
validated.each do |item|
  blind_id = item['blind_package_id']
  stage = item['stage']
  canonical_path = item['canonical_path']
  if File.file?(canonical_path)
    existing = JSON.parse(File.binread(canonical_path))
    raise 'refusing to overwrite successful canonical response' if existing['status'] == 'ok'
    preserved = File.join(root, 'results', 'provider_failures_v5', model, 'cloudflare524_retry', blind_id, "#{stage}.json")
    raise 'retry backup already exists' if File.exist?(preserved)
    FileUtils.mkdir_p(File.dirname(preserved))
    File.rename(canonical_path, preserved)
  end
  response = item['response']
  source_sha256 = Digest::SHA256.file(item['source_path']).hexdigest
  response['proxy_compatible_call_id'] = response['job_id']
  response['job_id'] = "localhost_#{response['job_id']}"
  response['accounting_id_amendment'] = 'namespace only; prompt, schema, and output text unchanged'
  FileUtils.mkdir_p(File.dirname(canonical_path))
  File.write(canonical_path, JSON.pretty_generate(response) + "\n")
  records << {
    'blind_package_id' => blind_id, 'stage' => stage,
    'localhost_source_sha256' => source_sha256,
    'canonical_response_sha256' => Digest::SHA256.file(canonical_path).hexdigest,
    'previous_proxy_failures_preserved' => true,
    'accounting_id_namespace_only' => true,
    'scientific_content_changed' => false
  }
end
summary = {
  'schema_version' => 'model_development_localhost_merge_v5', 'model' => model,
  'records' => records, 'rejected' => rejected,
  'merged_count' => records.length, 'rejected_count' => rejected.length,
  'new_model_calls_by_merger' => 0,
  'all_proxy_failures_preserved' => true,
  'scientific_inputs_or_output_text_changed' => false,
  'icml_ready' => false
}
path = File.join(root, 'results', "localhost_merge_v5_#{model}.json")
raise 'localhost merge ledger already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ merged: records.length, rejected: rejected.length, new_model_calls: 0 })
