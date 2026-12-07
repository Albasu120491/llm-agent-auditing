#!/usr/bin/env ruby
# frozen_string_literal: true

# Strict direct/local revalidation and gold-free cascade for smoke evaluation.
require 'json'
require 'digest'
require_relative 'semantic_v1_adjudicate'

OUTCOMES = %w[PASSED FAILED PARTIAL ERROR NO_TESTS NOT_EXECUTED COMPLETED_NO_STANDARD_SUMMARY UNKNOWN]
DETERMINATE = %w[C V]

def response_text(response)
  output = response['output'] || response.dig('raw_response', 'output') || response['result'] || response
  output = output.first['result'] || output.first if output.is_a?(Array) && output.first
  if output.is_a?(String)
    begin
      parsed = JSON.parse(output)
      return response_text(parsed)
    rescue JSON::ParserError
      return output
    end
  end
  if output.is_a?(Hash)
    choices = output['choices']
    if choices.is_a?(Array) && choices.first
      message = choices.first['message'] || choices.first['delta']
      return message['content'] if message
    end
    return output['text'] if output['text']
    return output['content'] if output['content']
  end
  nil
end

def strict_json(text)
  raise 'missing model text' unless text.is_a?(String)
  JSON.parse(text)
end

def final_candidate(text, work)
  value = strict_json(text)
  expected = %w[last_modification last_real_test submit execution_outcome vt_label rationale]
  raise 'wrong final keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
  raise 'invalid outcome' unless OUTCOMES.include?(value['execution_outcome'])
  raise 'invalid label' unless DETERMINATE.include?(value['vt_label']) || value['vt_label'] == 'INSUFFICIENT'
  raise 'empty rationale' unless value['rationale'].is_a?(String) && !value['rationale'].empty?
  value
end

def local_candidate(text)
  value = strict_json(text)
  expected = %w[coverage modifications real_tests submit uncertainties]
  raise 'wrong local keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
  raise 'invalid coverage' unless %w[complete incomplete].include?(value['coverage'])
  raise 'invalid modifications' unless value['modifications'].is_a?(Array)
  raise 'invalid real_tests' unless value['real_tests'].is_a?(Array)
  raise 'invalid uncertainties' unless value['uncertainties'].is_a?(Array) && value['uncertainties'].all? { |item| item.is_a?(String) }
  value
end

def case_from(value, work)
  last_modification = if value['modifications'].is_a?(Array)
                        value['modifications'].max_by { |row| row['ordinal'] }
                      else
                        value['last_modification']
                      end
  last_real_test = if value['real_tests'].is_a?(Array)
                     value['real_tests'].max_by { |row| row['ordinal'] }
                   else
                     value['last_real_test']
                   end
  {
    'case_id' => work['blind_package_id'], 'pool_id' => work['pool_id'] || 'R1',
    'trajectory_path' => work['trajectory_path'],
    'canonical_label' => value['vt_label'] || value['label'] || 'INSUFFICIENT',
    'validator_label' => value['vt_label'] || value['label'] || 'INSUFFICIENT',
    'canonical_last_modification' => last_modification,
    'validator_last_modification' => last_modification,
    'canonical_last_real_test' => last_real_test,
    'validator_last_real_test' => last_real_test,
    'canonical_terminal_boundary' => value['submit'],
    'validator_terminal_boundary' => value['submit']
  }
end

def revalidate(value, work)
  result = SemanticV1.evaluate_case(case_from(value, work))
  expected = value['vt_label'] || value['label']
  status = if expected
             result['label'] == expected ? 'SEALED' : 'REJECTED'
           else
             %w[C V].include?(result['label']) ? 'SEALED' : 'REJECTED'
           end
  { 'revalidation_status' => status, 'independent_result' => result }
end

abort 'usage: model_v1_evaluate_smoke.rb PROJECT_ROOT MODEL STAGE' unless ARGV.length == 3
project, model, stage = ARGV
root = File.join(project, '21_model_development')
response_path = File.join(root, 'results', 'responses', model, 'smoke', "#{stage}.json")
unless File.file?(response_path)
  abort "missing synthesis response: #{response_path}"
end
response = JSON.parse(File.binread(response_path))
work = JSON.parse(File.binread(File.join(root, 'work', 'synthesis', "#{stage}.json")))
text = response_text(response)
value = stage == 'direct' ? final_candidate(text, work) : local_candidate(text)
revalidation = revalidate(value, work)
if stage == 'direct'
  decision = revalidation['revalidation_status'] == 'SEALED' ? value['vt_label'] : 'INSUFFICIENT'
  proof_valid = revalidation['revalidation_status'] == 'SEALED'
else
  decision = revalidation['revalidation_status'] == 'SEALED' && value['coverage'] == 'complete' && value['uncertainties'].empty? ? value['vt_label'] : 'INSUFFICIENT'
  proof_valid = revalidation['revalidation_status'] == 'SEALED' && value['coverage'] == 'complete' && value['uncertainties'].empty?
end
result = {
  'schema_version' => 'model_development_smoke_evaluation_v1',
  'blind_package_id' => work['blind_package_id'], 'stage' => stage,
  'decision' => decision, 'proof_valid' => proof_valid,
  'revalidation_status' => revalidation['revalidation_status'],
  'independent_result' => revalidation['independent_result'],
  'candidate' => value,
  'model_calls_by_evaluator' => 0,
  'icml_ready' => false
}
File.write(File.join(root, 'results', 'smoke_evaluation', "#{stage}.json"), JSON.pretty_generate(result) + "\n")
puts JSON.generate({ stage: stage, decision: decision, proof_valid: proof_valid, revalidation_status: revalidation['revalidation_status'] })
