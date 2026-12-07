#!/usr/bin/env ruby
# frozen_string_literal: true

# Reuse validated smoke responses in the full grid without another model call.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

abort 'usage: model_v5_reuse_smoke.rb PROJECT_ROOT MODEL' unless ARGV.length == 2
project, model = ARGV
root = File.join(project, '21_model_development')
selection = JSON.parse(File.binread(File.join(root, 'protocol', 'smoke_packages_v5.json')))
gate = JSON.parse(File.binread(File.join(root, 'results', "smoke_gate_v5_#{model}.json")))
raise 'smoke gate has not passed' unless gate['passed'] && gate['development_grid_authorized']
records = []
(selection['long_multi_chunk'] + [selection['single_window']]).each do |package|
  blind_id = package['blind_package_id']
  source_dir = if blind_id == selection['single_window']['blind_package_id']
                 File.join(root, 'results', 'responses', model, 'smoke_v5')
               else
                 File.join(root, 'results', 'responses', model, 'long_smoke_v5', blind_id)
               end
  package['chunk_count'].times do |index|
    name = format('chunk_%06d.json', index)
    source = File.join(source_dir, name)
    destination = File.join(root, 'results', 'responses', model, 'chunks_v5', blind_id, name)
    raise "destination already exists: #{destination}" if File.exist?(destination)
    work = JSON.parse(File.binread(File.join(root, 'work', 'chunks_v5', blind_id, name)))
    response = JSON.parse(File.binread(source))
    request = response['request'] || response['request_metadata']
    raise 'smoke prompt mismatch during reuse' unless request && request.dig('input', 'prompt') == work['prompt']
    ModelV5.verify_response_format!(request, work)
    ModelV5.parse_chunk_candidate(ModelV5.response_text(response), work)
    FileUtils.mkdir_p(File.dirname(destination))
    File.binwrite(destination, File.binread(source))
    records << {
      'blind_package_id' => blind_id, 'chunk_sequence' => index,
      'source_sha256' => Digest::SHA256.file(source).hexdigest,
      'destination_sha256' => Digest::SHA256.file(destination).hexdigest,
      'model_calls' => 0
    }
  end
end
ledger = {
  'schema_version' => 'model_development_smoke_reuse_v5', 'model' => model,
  'reused_responses' => records.length, 'records' => records,
  'new_model_calls' => 0, 'smoke_gate_sha256' => Digest::SHA256.file(File.join(root, 'results', "smoke_gate_v5_#{model}.json")).hexdigest,
  'icml_ready' => false
}
path = File.join(root, 'results', "smoke_reuse_v5_#{model}.json")
raise 'reuse ledger already exists' if File.exist?(path)
File.write(path, JSON.pretty_generate(ledger) + "\n")
puts JSON.generate({ reused_responses: records.length, new_model_calls: 0 })
