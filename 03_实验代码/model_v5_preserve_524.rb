#!/usr/bin/env ruby
# frozen_string_literal: true

# Preserve first-attempt Cloudflare 524 failures before the frozen second-attempt retry.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v5_preserve_524.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
records = []
response_root = File.join(root, 'results', 'responses', model, 'grid_synthesis_v5', model)
Dir.glob(File.join(response_root, '**', '*.json')).sort.each do |path|
  response = JSON.parse(File.binread(path))
  next unless response['status'] == 'FAILED'
  attempts = Array(response.dig('remote_result', 'attempts'))
  next unless attempts.any? { |attempt| attempt['http_status'] == 524 }

  blind_id = response['blind_package_id']
  stage = response['stage']
  destination = File.join(root, 'results', 'provider_failures_v5', model, 'cloudflare524', blind_id, "#{stage}.json")
  raise "524 failure backup exists: #{destination}" if File.exist?(destination)
  FileUtils.mkdir_p(File.dirname(destination))
  sha256 = Digest::SHA256.file(path).hexdigest
  File.rename(path, destination)
  records << {
    'blind_package_id' => blind_id, 'stage' => stage,
    'source_sha256' => sha256, 'preserved_at' => destination,
    'attempt_count' => attempts.length, 'retryable_status' => 524,
    'second_attempt_authorized' => attempts.length < 2
  }
end
ledger = {
  'schema_version' => 'model_development_cloudflare524_failures_v5', 'model' => model,
  'count' => records.length, 'records' => records,
  'first_runner_completed_before_preservation' => true,
  'retry_policy' => 'one additional attempt, retry_after backoff, new call root; no schema/content retry',
  'resume_call_root' => 'remote_calls_v5/qwen2.5-32b-instruct-a100/grid_synthesis_retry524',
  'scientific_inputs_changed' => false, 'icml_ready' => false
}
path = File.join(root, 'results', "cloudflare524_failures_v5_#{model}.json")
raise '524 failure ledger already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(ledger) + "\n")
puts JSON.generate({ preserved_524_failures: records.length, second_attempts_authorized: records.count { |row| row['second_attempt_authorized'] } })
