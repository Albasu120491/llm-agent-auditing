#!/usr/bin/env ruby
# frozen_string_literal: true

# Strict direct/local revalidation and public-proof-only cascade for v2 smoke.
require 'json'
require 'digest'
require 'fileutils'
require_relative 'model_v4_common'

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  File.write(path, JSON.pretty_generate(value) + "\n")
end

def maybe_write_cascade(root, model, blind_id)
  directory = File.join(root, 'results', 'smoke_evaluation_v4', model, blind_id)
  direct_path = File.join(directory, 'direct.json')
  local_path = File.join(directory, 'local.json')
  return unless File.file?(direct_path) && File.file?(local_path)

  direct = JSON.parse(File.binread(direct_path))
  local = JSON.parse(File.binread(local_path))
  route = ModelV4.cascade_route(direct, local)
  cascade = {
    'schema_version' => 'model_development_smoke_cascade_v4',
    'blind_package_id' => blind_id, 'model' => model,
    'decision' => route['decision'],
    'cascade_path' => route['cascade_path'],
    'local_proof_valid' => local['proof_valid'],
    'local_decision' => local['decision'], 'direct_decision' => direct['decision'],
    'routing_uses_gold_or_reference' => false,
    'direct_sha256' => Digest::SHA256.file(direct_path).hexdigest,
    'local_sha256' => Digest::SHA256.file(local_path).hexdigest,
    'model_calls_by_evaluator' => 0, 'icml_ready' => false
  }
  write_json(File.join(directory, 'cascade.json'), cascade)
end

abort 'usage: model_v4_evaluate_smoke.rb PROJECT_ROOT MODEL STAGE' unless ARGV.length == 3
project, model, stage = ARGV
abort 'stage must be direct or local' unless %w[direct local].include?(stage)
root = File.join(project, '21_model_development')
chunk_manifest = JSON.parse(File.binread(File.join(root, 'work', 'chunk_manifest_v4.json')))
blind_id = chunk_manifest['smoke_blind_package_id']
work = JSON.parse(File.binread(File.join(root, 'work', 'synthesis_v4', model, blind_id, "#{stage}.json")))
response_path = File.join(root, 'results', 'responses', model, 'synthesis_v4', blind_id, "#{stage}.json")
abort "missing synthesis response: #{response_path}" unless File.file?(response_path)
response = JSON.parse(File.binread(response_path))
output_dir = File.join(root, 'results', 'smoke_evaluation_v4', model, blind_id)
result = {
  'schema_version' => 'model_development_smoke_evaluation_v4',
  'blind_package_id' => blind_id, 'stage' => stage, 'model' => model,
  'source_work_sha256' => Digest::SHA256.file(File.join(root, 'work', 'synthesis_v4', model, blind_id, "#{stage}.json")).hexdigest,
  'source_response_sha256' => Digest::SHA256.file(response_path).hexdigest,
  'provider' => ModelV4.provider_metrics(response),
  'model_calls_by_evaluator' => 0, 'icml_ready' => false
}
begin
  request = response['request'] || response['request_metadata']
  prompt = request && request.dig('input', 'prompt')
  raise 'prompt transport mismatch' unless prompt == work['prompt'] && Digest::SHA256.hexdigest(prompt) == work['prompt_sha256']
  ModelV4.verify_response_format!(request, work)
  status = response['status'] || response.dig('raw_response', 'status')
  raise "provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
  text = ModelV4.response_text(response)
  value = stage == 'direct' ? ModelV4.final_candidate(text) : ModelV4.local_candidate(text)
  ModelV4.validate_synthesis_references!(value, work, stage)
  revalidation = ModelV4.revalidate(value, work)
  independent = revalidation['independent_result']
  if stage == 'direct'
    decision = value['vt_label']
    proof_valid = revalidation['revalidation_status'] == 'SEALED' && ModelV4::DETERMINATE.include?(decision)
    unsupported = ModelV4::DETERMINATE.include?(decision) && !proof_valid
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
maybe_write_cascade(root, model, blind_id)
puts JSON.generate({ stage: stage, operational_status: result['operational_status'], decision: result['decision'], proof_valid: result['proof_valid'], revalidation_status: result['revalidation_status'] })
exit(result['operational_status'] == 'OK' ? 0 : 1)
