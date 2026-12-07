#!/usr/bin/env ruby
# frozen_string_literal: true

# Pre-smoke transport verification: exact serving tokenizer must fit every frozen
# prompt plus max_tokens inside max_model_len. Read-only; writes one artifact.
require 'json'
require 'digest'
require 'net/http'
require 'uri'
require 'fileutils'

abort 'usage: indexed_v6_context_check.rb PROJECT_ROOT MODEL BASE_URL KEY_FILE' unless ARGV.length == 4
project, model, base_url, key_file = ARGV
root = File.join(project, '22_indexed_local_proof')
grid = JSON.parse(File.binread(File.join(root, 'protocol', 'development_grid_v6_freeze.json')))
api_key = File.read(key_file).strip
uri = URI.join(base_url, '/tokenize')
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v6.json')))
rows = []
errors = []
manifest['records'].each do |record|
  %w[direct local].each do |stage|
    work = JSON.parse(File.binread(File.join(root, 'work', record['blind_package_id'], "#{stage}.json")))
    body = { 'model' => grid['model_id'], 'messages' => [{ 'role' => 'user', 'content' => work['prompt'] }] }
    request = Net::HTTP::Post.new(uri)
    request['Authorization'] = "Bearer #{api_key}"
    request['Content-Type'] = 'application/json'
    request.body = JSON.generate(body)
    http = Net::HTTP.new(uri.host, uri.port)
    http.use_ssl = uri.scheme == 'https'
    http.open_timeout = 30
    http.read_timeout = 120
    response = http.request(request)
    parsed = begin
      JSON.parse(response.body.to_s)
    rescue JSON::ParserError
      nil
    end
    count = parsed.is_a?(Hash) ? parsed['count'] : nil
    max_len = parsed.is_a?(Hash) ? parsed['max_model_len'] : nil
    fits = count.is_a?(Integer) && max_len.is_a?(Integer) && count + grid['max_tokens'] <= max_len
    errors << "#{record['blind_package_id']}/#{stage}: tokenize http #{response.code}" unless response.code.to_i == 200 && count.is_a?(Integer)
    errors << "#{record['blind_package_id']}/#{stage}: context overflow #{count}+#{grid['max_tokens']}>#{max_len}" if count.is_a?(Integer) && !fits
    rows << {
      'blind_package_id' => record['blind_package_id'], 'stage' => stage,
      'prompt_sha256' => work['prompt_sha256'], 'prompt_bytes' => work['prompt'].bytesize,
      'token_count' => count, 'max_model_len_reported' => max_len,
      'max_tokens' => grid['max_tokens'], 'fits' => fits,
      'evidence_budget_policy' => record['evidence_budget_policy']
    }
  end
end
summary = {
  'schema_version' => 'indexed_local_proof_context_fitness_v6',
  'model' => model, 'pod_id' => grid.dig('transport', 'pod_id'),
  'tokenizer_source' => 'serving /tokenize endpoint, frozen model revision snapshot',
  'planned_prompts' => rows.length, 'checked' => rows.count { |row| row['token_count'].is_a?(Integer) },
  'all_fit' => errors.empty?, 'max_token_count' => rows.map { |row| row['token_count'] }.compact.max,
  'max_model_len_required' => grid['max_tokens'], 'errors' => errors, 'rows' => rows,
  'model_calls_for_generation' => 0, 'icml_ready' => false
}
path = File.join(root, 'results', 'context_fitness_v6.json')
raise 'context fitness artifact already exists' if File.exist?(path)
FileUtils.mkdir_p(File.dirname(path))
File.write(path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ all_fit: summary['all_fit'], checked: summary['checked'], max_token_count: summary['max_token_count'], errors: errors })
exit(errors.empty? ? 0 : 1)