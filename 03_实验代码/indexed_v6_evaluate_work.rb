#!/usr/bin/env ruby
# frozen_string_literal: true

# Evaluate indexed direct/local candidates and preserve route-aware proof provenance.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'indexed_v6_common'
require_relative 'indexed_v6_public_oracle'

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

def maybe_write_cascade(output_dir, model, blind_id)
  direct_path = File.join(output_dir, 'direct.json')
  local_path = File.join(output_dir, 'local.json')
  return unless File.file?(direct_path) && File.file?(local_path)

  direct = JSON.parse(File.binread(direct_path))
  local = JSON.parse(File.binread(local_path))
  return if [direct, local].any? { |result| result['operational_status'] == 'IMPLEMENTATION_ERROR' }

  route = ModelV5.cascade_route(direct, local)
  write_json(File.join(output_dir, 'cascade.json'), {
    'schema_version' => 'indexed_local_proof_cascade_v6', 'blind_package_id' => blind_id, 'model' => model,
    'decision' => route['decision'],
    'operational_status' => route['decision'] == 'NO_VALID_OUTPUT' ? 'NO_VALID_OUTPUT' : 'OK',
    'cascade_path' => route['cascade_path'],
    'proof_valid' => route['proof_valid'], 'unsupported_definitive' => route['unsupported_definitive'],
    'revalidation_status' => route['revalidation_status'],
    'proof_rejection_reason' => route['proof_rejection_reason'],
    'local_proof_valid' => local['proof_valid'], 'local_decision' => local['decision'], 'direct_decision' => direct['decision'],
    'routing_uses_gold_or_reference' => false,
    'routing_uses_native_information_hidden_from_model' => false,
    'direct_sha256' => Digest::SHA256.file(direct_path).hexdigest,
    'local_sha256' => Digest::SHA256.file(local_path).hexdigest,
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  })
end

abort 'usage: indexed_v6_evaluate_work.rb MODEL STAGE WORK_PATH RESPONSE_PATH OUTPUT_DIR' unless ARGV.length == 5
model, stage, work_path, response_path, output_dir = ARGV
abort 'stage must be direct or local' unless %w[direct local].include?(stage)
project = File.expand_path('..', __dir__)
grid, = IndexedV6.verify_analysis_freeze(project)
runtime = JSON.parse(File.binread(File.join(project, '22_indexed_local_proof', 'protocol', 'runtime_v6.json')))
work = JSON.parse(File.binread(work_path))
abort 'work stage mismatch' unless work['stage'] == stage
abort 'model key differs from frozen grid' unless model == grid['model']
blind_id = work['blind_package_id']
response_exists = File.file?(response_path)
result = {
  'schema_version' => 'indexed_local_proof_evaluation_v6', 'blind_package_id' => blind_id,
  'stage' => stage, 'model' => model,
  'source_work_sha256' => Digest::SHA256.file(work_path).hexdigest,
  'source_response_sha256' => response_exists ? Digest::SHA256.file(response_path).hexdigest : nil,
  'provider' => nil, 'model_calls_by_evaluator' => 0, 'icml_ready' => false
}
begin
  raise "missing response: #{response_path}" unless response_exists

  response = JSON.parse(File.binread(response_path))
  raise 'response envelope must be an object' unless response.is_a?(Hash)

  result['provider'] = ModelV5.provider_metrics(response)
  raise 'response package mismatch' unless response['blind_package_id'] == blind_id
  raise 'response stage mismatch' unless response['stage'] == stage
  raise 'response work digest mismatch' unless response['source_work_sha256'] == result['source_work_sha256']
  raise 'model id mismatch' unless response['model_id'] == grid['model_id']
  raise 'model revision mismatch' unless response['model_revision'] == grid['model_revision']
  raise 'pod provenance mismatch' unless response['pod_id'] == runtime['pod_id'] && response.dig('request', 'endpointId') == "pod:#{runtime['pod_id']}"
  raise 'work reference sample mismatch' unless work['reference_sample_sha256'] == grid['reference_sample_sha256']
  {
    'seed' => grid['seed'], 'max_tokens' => grid['max_tokens'], 'temperature' => grid['temperature']
  }.each do |key, expected|
    raise "work #{key} mismatch" unless work[key] == expected
    raise "response #{key} mismatch" unless response.dig('request', 'input', key) == expected
  end
  request = response['request'] || response['request_metadata']
  prompt = request && request.dig('input', 'prompt')
  raise 'prompt transport mismatch' unless prompt == work['prompt'] && Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  ModelV5.verify_response_format!(request, work)
  status = response['status'] || response.dig('raw_response', 'status')
  raise "provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
  IndexedV6.verify_provider_completion!(response)
  usage = result.dig('provider', 'usage')
  usage_complete = usage.is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| usage[key].is_a?(Integer) && usage[key] >= 0 }
  raise 'provider token usage missing or incomplete' unless usage_complete

  value = stage == 'direct' ? IndexedV6.final_candidate(ModelV5.response_text(response)) : IndexedV6.local_candidate(ModelV5.response_text(response))
  IndexedV6.validate_synthesis_references!(value, work, stage)
  revalidation = IndexedV6Public.revalidate(work, value)
  independent = revalidation['independent_result']
  if independent['outcome'] == 'UNRESOLVED_IMPLEMENTATION' || revalidation['revalidation_status'] == 'IMPLEMENTATION_ERROR'
    raise IndexedV6::IndependentImplementationError, independent['reason'].to_s
  end

  public_proof_eligible = work['public_proof_eligible'] == true
  if stage == 'direct'
    decision = value['vt_label']
    public_oracle_valid = revalidation['revalidation_status'] == 'SEALED' && ModelV5::DETERMINATE.include?(decision)
  else
    public_oracle_valid = revalidation['revalidation_status'] == 'SEALED' && value['coverage'] == 'complete' && value['uncertainties'].empty? && ModelV5::DETERMINATE.include?(independent['label'])
    decision = public_oracle_valid && public_proof_eligible ? independent['label'] : 'INSUFFICIENT'
  end
  proof_valid = public_oracle_valid && public_proof_eligible && ModelV5::DETERMINATE.include?(decision)
  unsupported = stage == 'direct' && ModelV5::DETERMINATE.include?(decision) && !proof_valid
  public_status = if !ModelV5::DETERMINATE.include?(decision)
                    'NOT_APPLICABLE'
                  elsif proof_valid
                    'SEALED'
                  else
                    'REJECTED'
                  end
  result.merge!({
    'operational_status' => 'OK', 'decision' => decision, 'proof_valid' => proof_valid,
    'unsupported_definitive' => unsupported, 'revalidation_status' => public_status,
    'proof_rejection_reason' => revalidation['proof_rejection_reason'],
    'public_oracle_valid' => public_oracle_valid,
    'public_oracle_label' => independent['label'],
    'public_proof_eligible' => public_proof_eligible,
    'public_revalidation_status' => public_status,
    'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX',
    'public_input_sha256' => revalidation['public_input_sha256'],
    'independent_result' => independent, 'candidate' => value
  })
rescue IndexedV6::IndependentImplementationError => error
  result.merge!({
    'operational_status' => 'IMPLEMENTATION_ERROR', 'decision' => 'NO_VALID_OUTPUT',
    'proof_valid' => false, 'unsupported_definitive' => false,
    'failure_class' => error.class.to_s, 'failure_reason' => error.message
  })
rescue StandardError => error
  result.merge!({
    'operational_status' => 'NO_VALID_OUTPUT', 'decision' => 'NO_VALID_OUTPUT',
    'proof_valid' => false, 'unsupported_definitive' => false,
    'failure_class' => error.class.to_s, 'failure_reason' => error.message
  })
end
write_json(File.join(output_dir, "#{stage}.json"), result)
maybe_write_cascade(output_dir, model, blind_id)
puts JSON.generate({ stage: stage, operational_status: result['operational_status'], decision: result['decision'], proof_valid: result['proof_valid'], revalidation_status: result['revalidation_status'] })
if result['operational_status'] == 'IMPLEMENTATION_ERROR'
  exit 3
else
  exit(result['operational_status'] == 'OK' ? 0 : 1)
end
