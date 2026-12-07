#!/usr/bin/env ruby
# frozen_string_literal: true

# Aggregate unique provider calls without turning missing usage or cost into zero.
require 'json'
require 'digest'
require 'fileutils'
require 'time'
require_relative 'model_v5_common'

POD_CREATED_AT = '2026-11-26T04:21:33.085Z'
POD_CATALOG_HOURLY = 2.19

def percentile(values, quantile)
  return nil if values.empty?

  sorted = values.sort
  position = (sorted.length - 1) * quantile
  lower = sorted[position.floor]
  upper = sorted[position.ceil]
  lower + (upper - lower) * (position - position.floor)
end

def normalized_usage(response)
  usage = ModelV5.provider_metrics(response)['usage']
  return { 'usage_complete' => false, 'prompt_tokens' => nil, 'completion_tokens' => nil, 'total_tokens' => nil, 'raw' => usage } unless usage.is_a?(Hash)

  prompt = usage['prompt_tokens'] || usage['input']
  completion = usage['completion_tokens'] || usage['output']
  total = usage['total_tokens'] || usage['total']
  total = prompt + completion if total.nil? && prompt.is_a?(Integer) && completion.is_a?(Integer)
  complete = [prompt, completion, total].all? { |value| value.is_a?(Integer) && value >= 0 }
  { 'usage_complete' => complete, 'prompt_tokens' => prompt, 'completion_tokens' => completion, 'total_tokens' => total, 'raw' => usage }
end

abort 'usage: model_v5_cost.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '21_model_development')
paths = Dir.glob(File.join(root, 'results', 'responses', '**', '*.json')) +
        Dir.glob(File.join(root, 'results', 'provider_failures_v5', '**', '*.json'))
records = {}
paths.each do |path|
  response = JSON.parse(File.binread(path))
  relative = path.delete_prefix("#{root}/")
  model = if relative.start_with?('results/responses/')
            relative.split('/')[2]
          else
            relative.split('/')[2]
          end
  job_id = response['job_id'] || response.dig('raw_response', 'id') || Digest::SHA256.file(path).hexdigest
  key = [model, job_id]
  record = {
    'model' => model, 'job_id' => job_id, 'path' => relative,
    'stage' => response['stage'], 'blind_package_id' => response['blind_package_id'],
    'provider_status' => response['status'] || response.dig('raw_response', 'status'),
    'usage' => normalized_usage(response),
    'endpoint_reported_cost' => ModelV5.provider_metrics(response)['endpoint_reported_cost'],
    'latency_ms' => ModelV5.provider_metrics(response)['execution_time_ms'] || response.dig('remote_result', 'total_client_latency_ms'),
    'attempt_count' => response.dig('remote_result', 'attempt_count') || 1,
    'source_sha256' => Digest::SHA256.file(path).hexdigest
  }
  if records[key]
    records[key]['duplicate_paths'] ||= []
    records[key]['duplicate_paths'] << relative
    records[key]['deduplicated_for_cost'] = true
  else
    records[key] = record
  end
end
rows = records.values.sort_by { |row| [row['model'], row['job_id'], row['path']] }
by_model = rows.group_by { |row| row['model'] }.map do |model, items|
  complete = items.select { |row| row.dig('usage', 'usage_complete') }
  costs = items.map { |row| row['endpoint_reported_cost'] }.select { |value| value.is_a?(Numeric) }
  latencies = items.map { |row| row['latency_ms'] }.select { |value| value.is_a?(Numeric) }
  [model, {
    'unique_provider_calls' => items.length,
    'usage_complete_calls' => complete.length,
    'usage_missing_calls' => items.length - complete.length,
    'prompt_tokens_known_sum' => complete.empty? ? nil : complete.sum { |row| row.dig('usage', 'prompt_tokens') },
    'completion_tokens_known_sum' => complete.empty? ? nil : complete.sum { |row| row.dig('usage', 'completion_tokens') },
    'total_tokens_known_sum' => complete.empty? ? nil : complete.sum { |row| row.dig('usage', 'total_tokens') },
    'endpoint_cost_complete_calls' => costs.length,
    'endpoint_cost_missing_calls' => items.length - costs.length,
    'endpoint_reported_cost_known_sum' => costs.empty? ? nil : costs.sum,
    'latency_complete_calls' => latencies.length,
    'latency_missing_calls' => items.length - latencies.length,
    'latency_ms_known_sum' => latencies.empty? ? nil : latencies.sum,
    'latency_ms_mean_known' => latencies.empty? ? nil : latencies.sum.to_f / latencies.length,
    'latency_ms_p50_known' => percentile(latencies, 0.5),
    'latency_ms_p95_known' => percentile(latencies, 0.95),
    'attempts_known_sum' => items.sum { |row| row['attempt_count'].to_i }
  }]
end.to_h
attempt_file_count = Dir.glob(File.join(root, 'results', 'remote_calls_v*', '**', 'response_attempt_*.txt')).length
public_endpoint_response_count = rows.count { |row| %w[qwen3-32b-awq b1dd8hy2hqo1nb].include?(row['model']) }
known_physical_attempts = attempt_file_count + public_endpoint_response_count
now = Time.now.utc
elapsed_hours = (now - Time.parse(POD_CREATED_AT).utc) / 3600.0
pod_estimate = elapsed_hours * POD_CATALOG_HOURLY
known_public_cost = rows.map { |row| row['endpoint_reported_cost'] }.select { |value| value.is_a?(Numeric) }.sum
summary = {
  'schema_version' => 'model_development_cost_summary_v5',
  'generated_at' => now.iso8601,
  'unique_provider_calls' => rows.length,
  'by_model' => by_model,
  'pod_lifecycle' => {
    'pod_id' => '36cm21cje9m61d', 'created_at' => POD_CREATED_AT,
    'elapsed_hours_at_snapshot' => elapsed_hours,
    'catalog_hourly_usd' => POD_CATALOG_HOURLY,
    'catalog_lifecycle_estimate_usd' => pod_estimate,
    'actual_invoice' => 'not_measured',
    'includes_idle_installation_and_inference_time' => true
  },
  'known_public_endpoint_cost_usd' => known_public_cost,
  'known_combined_cost_usd' => known_public_cost + pod_estimate,
  'development_cap_usd' => 100.0,
  'development_cap_exceeded' => known_public_cost + pod_estimate > 100.0,
  'manual_invalid_calls_without_raw_cost' => 2,
  'local_response_attempt_files' => attempt_file_count,
  'public_endpoint_responses' => public_endpoint_response_count,
  'known_physical_attempts' => known_physical_attempts,
  'physical_attempt_accounting_complete' => false,
  'accounting_completeness_is_provider_call_completeness' => false,
  'missing_usage_or_cost_filled_with_zero' => false,
  'cost_note' => 'Known sums only; endpoint-reported cost and catalog lifecycle estimates are not invoices.',
  'icml_ready' => false
}
ledger_path = File.join(root, 'results', 'cost_ledger_v5.jsonl')
File.write(ledger_path, rows.map { |row| JSON.generate(row) + "\n" }.join)
File.write(File.join(root, 'results', 'cost_summary_v5.json'), JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ unique_provider_calls: rows.length, by_model: by_model, known_combined_cost_usd: summary['known_combined_cost_usd'], development_cap_exceeded: summary['development_cap_exceeded'] })
exit(summary['development_cap_exceeded'] ? 1 : 0)
