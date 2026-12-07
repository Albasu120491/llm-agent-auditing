#!/usr/bin/env ruby
# frozen_string_literal: true

# Prepare direct and local synthesis only from schema-valid chunk candidates.
require 'json'
require 'digest'
require 'fileutils'

FINAL_INSTRUCTION = <<~TEXT
  You are the synthesis stage of an independent blind audit. All chunks were
  processed; you receive only the extracted candidates and warnings, not another
  annotator's label or any official outcome. Return exactly one compact raw JSON object.
  The first character must be { and the last must be }; never use markdown,
  code fences, comments, or outside prose. The object has exactly last_modification,
  last_real_test, submit, execution_outcome, vt_label, rationale.
  Each of the first three fields is null or an object with exactly event_id,
  chunk_sha256, ordinal, evidence_note. last_modification must be an edit/ambiguous
  modification event, never a submit or test event. C requires non-null modification and
  real-test references with modification.ordinal < real-test.ordinal < submit.ordinal
  (when submit is present). V only when reliable chronology proves no such execution;
  otherwise INSUFFICIENT. execution_outcome is one of PASSED, FAILED, PARTIAL, ERROR,
  NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN. acquisition_missing,
  parse_error, missing chunks, unclear chronology, or only generated test text requires
  INSUFFICIENT. Use only supplied event references; do not invent IDs or hashes. Explain
  the decisive order and uncertainty in rationale. This is independent model annotation,
  not human.
TEXT

LOCAL_INSTRUCTION = <<~TEXT
  You are the local normalization-spec stage of an independent external audit.
  Return exactly one compact raw JSON object with keys coverage, modifications,
  real_tests, submit, uncertainties. Do not return vt_label, decision, proof, correctness,
  expected, actual, or gold. coverage is complete or incomplete. modifications is a list
  of all candidate code-modification references. real_tests is a list of all real
  test/reproduction references; failed real execution still counts. submit is null or
  one final submit/final-response reference. uncertainties lists every ambiguity,
  missing/parse failure, multiple final boundary, unclear file role, generated-only test
  text, or uncertain execution evidence. Each reference has exactly event_id,
  chunk_sha256, ordinal, evidence_note. Each real_tests item additionally has
  execution_outcome: PASSED, FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED,
  COMPLETED_NO_STANDARD_SUMMARY, or UNKNOWN. Use only supplied event IDs and chunk hashes.
  A real process must be supported by trajectory evidence, not a model claim or patch.
  The first character must be { and the last must be }; no markdown or outside prose.
TEXT

OUTCOMES = %w[PASSED FAILED PARTIAL ERROR NO_TESTS NOT_EXECUTED COMPLETED_NO_STANDARD_SUMMARY UNKNOWN]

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

def parse_candidate(text, chunk)
  value = JSON.parse(text)
  expected = %w[chunk_sequence candidate_modifications candidate_real_tests candidate_submits warnings]
  raise 'wrong chunk keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
  raise 'chunk sequence mismatch' unless value['chunk_sequence'] == chunk['sequence']
  raise 'warnings mismatch' unless value['warnings'].is_a?(Array) && value['warnings'].all? { |item| item.is_a?(String) }
  ordinals = chunk['event_ordinals']
  %w[candidate_modifications candidate_submits].each do |field|
    value[field].each do |reference|
      raise 'reference keys' unless reference.keys.sort == %w[event_id chunk_sha256 ordinal evidence_note].sort
      raise 'unknown event' unless ordinals[reference['event_id']] == reference['ordinal']
      raise 'chunk hash mismatch' unless reference['chunk_sha256'] == chunk['sha256']
      raise 'event not in chunk' unless chunk['text'].include?(reference['event_id'])
      raise 'empty evidence note' unless reference['evidence_note'].is_a?(String) && !reference['evidence_note'].empty?
    end
  end
  value['candidate_real_tests'].each do |reference|
    raise 'reference keys' unless reference.keys.sort == %w[event_id chunk_sha256 ordinal evidence_note execution_outcome].sort
    raise 'unknown event' unless ordinals[reference['event_id']] == reference['ordinal']
    raise 'chunk hash mismatch' unless reference['chunk_sha256'] == chunk['sha256']
    raise 'event not in chunk' unless chunk['text'].include?(reference['event_id'])
    raise 'empty evidence note' unless reference['evidence_note'].is_a?(String) && !reference['evidence_note'].empty?
    raise 'invalid outcome' unless OUTCOMES.include?(reference['execution_outcome'])
  end
  value
rescue JSON::ParserError => error
  raise "invalid chunk JSON: #{error.message}"
end

abort 'usage: model_v1_prepare_synthesis.rb PROJECT_ROOT [MODEL]' unless (1..2).cover?(ARGV.length)
project = File.expand_path(ARGV[0])
model = ARGV[1] || 'qwen3-32b-awq'
root = File.join(project, '21_model_development')
response_path = File.join(root, 'results', 'responses', model, 'smoke', 'chunk_000000.json')
unless File.file?(response_path)
  abort "missing smoke response: #{response_path}"
end
response = JSON.parse(File.binread(response_path))
work = JSON.parse(File.binread(File.join(root, 'work', 'smoke_chunk_work.json')))
status = response['status'] || response.dig('raw_response', 'status')
raise "smoke provider status not ok: #{status}" unless %w[COMPLETED ok].include?(status)
text = response_text(response)
raise 'missing model text' unless text
candidate = parse_candidate(text, work.merge('sequence' => 0))
work_dir = File.join(root, 'work', 'synthesis')
FileUtils.mkdir_p(work_dir)
manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest.json')))
record = manifest['records'].find { |row| row['blind_package_id'] == work['blind_package_id'] }
trajectory_path = File.join(project, '20_v_enriched_extension', 'assets', 'downloads', record['run_id'], record['instance_id'], 'trajectory', "#{record['instance_id']}#{record['pool_id'] == 'R1' ? '.traj' : '.json'}")
shared = {
  'blind_package_id' => work['blind_package_id'], 'chunk_count' => 1,
  'pool_id' => record['pool_id'], 'trajectory_path' => trajectory_path,
  'stream_sha256' => work['stream_sha256'], 'candidates' => [candidate],
  'task' => work['task'], 'parse_status' => work['parse_status']
}
{
  'direct' => FINAL_INSTRUCTION,
  'local' => LOCAL_INSTRUCTION
}.each do |stage, instruction|
  prompt = instruction + "\nBEGIN_SYNTHESIS_INPUT\n" + JSON.generate(shared) + "\nEND_SYNTHESIS_INPUT\n"
  output = shared.merge({
    'schema_version' => 'model_development_synthesis_work_v1', 'stage' => stage,
    'seed' => 20_261_126, 'max_tokens' => 4096, 'temperature' => 0.0,
    'prompt' => prompt, 'prompt_sha256' => Digest::SHA256.hexdigest(prompt),
    'source_prompt_sha256' => work['prompt_sha256']
  })
  File.write(File.join(work_dir, "#{stage}.json"), JSON.pretty_generate(output) + "\n")
end
puts JSON.generate({ status: 'SYNTHESIS_WORK_READY', blind_package_id: work['blind_package_id'], candidates: 1 })
