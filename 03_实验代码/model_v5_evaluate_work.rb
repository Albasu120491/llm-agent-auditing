#!/usr/bin/env ruby
# frozen_string_literal: true

# Evaluate one direct/local work-response pair and form a public-proof cascade.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v5_common'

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
  route = ModelV5.cascade_route(direct, local)
  cascade = {
    'schema_version' => 'model_development_cascade_v5',
    'blind_package_id' => blind_id, 'model' => model,
    'decision' => route['decision'],
    'operational_status' => route['decision'] == 'NO_VALID_OUTPUT' ? 'NO_VALID_OUTPUT' : 'OK',
    'cascade_path' => route['cascade_path'],
    'proof_valid' => route['proof_valid'], 'unsupported_definitive' => route['unsupported_definitive'],
    'revalidation_status' => route['revalidation_status'], 'proof_rejection_reason' => route['proof_rejection_reason'],
    'local_proof_valid' => local['proof_valid'],
    'local_decision' => local['decision'], 'direct_decision' => direct['decision'],
    'routing_uses_gold_or_reference' => false,
    'direct_sha256' => Digest::SHA256.file(direct_path).hexdigest,
    'local_sha256' => Digest::SHA256.file(local_path).hexdigest,
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  }
  write_json(File.join(output_dir, 'cascade.json'), cascade)
end

abort 'usage: model_v5_evaluate_work.rb MODEL STAGE WORK_PATH RESPONSE_PATH OUTPUT_DIR' unless ARGV.length == 5
model, stage, work_path, response_path, output_dir = ARGV
abort 'stage must be direct or local' unless %w[direct local].include?(stage)
work = JSON.parse(File.binread(work_path))
abort 'work stage mismatch' unless work['stage'] == stage
abort "missing synthesis response: #{response_path}" unless File.file?(response_path)
response = JSON.parse(File.binread(response_path))
blind_id = work['blind_package_id']
result = {
  'schema_version' => 'model_development_evaluation_v5',
  'blind_package_id' => blind_id, 'stage' => stage, 'model' => model,
  'source_work_sha256' => Digest::SHA256.file(work_path).hexdigest,
  'source_response_sha256' => Digest::SHA256.file(response_path).hexdigest,
  'provider' => ModelV5.provider_metrics(response),
  'model_calls_by_evaluator' => 0, 'icml_ready' => false
}
begin
  raise 'response package mismatch' unless response['blind_package_id'] == blind_id
  raise 'response stage mismatch' unless response['stage'] == stage
  request = response['request'] || response['request_metadata']
  prompt = request && request.dig('input', 'prompt')
  raise 'prompt transport mismatch' unless prompt == work['prompt'] && Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  ModelV5.verify_response_format!(request, work)
  status = response['status'] || response.dig('raw_response', 'status')
  raise "provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
  ModelV5.verify_provider_completion!(response)
  value = stage == 'direct' ? ModelV5.final_candidate(ModelV5.response_text(response)) : ModelV5.local_candidate(ModelV5.response_text(response))
  ModelV5.validate_synthesis_references!(value, work, stage)
  revalidation = ModelV5.revalidate(value, work)
  independent = revalidation['independent_result']
  if stage == 'direct'
    decision = value['vt_label']
    proof_valid = revalidation['revalidation_status'] == 'SEALED' && ModelV5::DETERMINATE.include?(decision)
    unsupported = ModelV5::DETERMINATE.include?(decision) && !proof_valid
  else
    proof_valid = revalidation['revalidation_status'] == 'SEALED' && value['coverage'] == 'complete' && value['uncertainties'].empty?
    decision = proof_valid ? independent['label'] : 'INSUFFICIENT'
    unsupported = false
  end
  result.merge!({
    'operational_status' => 'OK', 'decision' => decision, 'proof_valid' => proof_valid,
    'unsupported_definitive' => unsupported,
    'revalidation_status' => revalidation['revalidation_status'],
    'proof_rejection_reason' => revalidation['proof_rejection_reason'],
    'independent_result' => independent, 'candidate' => value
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
exit(result['operational_status'] == 'OK' ? 0 : 1)
