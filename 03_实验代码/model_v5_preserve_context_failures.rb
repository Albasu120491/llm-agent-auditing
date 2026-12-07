#!/usr/bin/env ruby
# frozen_string_literal: true

# Preserve 16K context failures before a 32K serving-capacity retry.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v5_preserve_context_failures.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
records = []
Dir.glob(File.join(root, 'results', 'responses', model, 'chunks_v5', '**', 'chunk_*.json')).sort.each do |path|
  response = JSON.parse(File.binread(path))
  next unless response['status'] == 'FAILED'
  messages = Array(response.dig('remote_result', 'attempts')).map { |attempt| JSON.generate(attempt['response_json']) }.join("\n")
  next unless messages.include?('maximum context length is 16384')

  blind_id = response['blind_package_id']
  name = File.basename(path)
  destination = File.join(root, 'results', 'provider_failures_v5', model, 'context16k', blind_id, name)
  raise "context failure backup exists: #{destination}" if File.exist?(destination)
  FileUtils.mkdir_p(File.dirname(destination))
  sha256 = Digest::SHA256.file(path).hexdigest
  File.rename(path, destination)
  records << {
    'blind_package_id' => blind_id, 'chunk_sequence' => response['chunk_sequence'],
    'source_sha256' => sha256, 'preserved_at' => destination,
    'error' => 'CONTEXT_LIMIT_16384', 'retry_authorized_only_after_32768_ready' => true
  }
end
ledger = {
  'schema_version' => 'model_development_context16k_failures_v5', 'model' => model,
  'count' => records.length, 'records' => records,
  'runner_paused_before_retry' => true, 'scientific_inputs_changed' => false,
  'icml_ready' => false
}
path = File.join(root, 'results', "context16k_failures_v5_#{model}.json")
raise 'context failure ledger already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(ledger) + "\n")
puts JSON.generate({ preserved_context_failures: records.length })
