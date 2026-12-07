#!/usr/bin/env ruby
# frozen_string_literal: true

# Shared strict transport, schema, and independent revalidation helpers.
require 'json'
require 'digest'
require_relative 'semantic_v1_adjudicate'

module ModelV2
  OUTCOMES = %w[PASSED FAILED PARTIAL ERROR NO_TESTS NOT_EXECUTED COMPLETED_NO_STANDARD_SUMMARY UNKNOWN].freeze
  DETERMINATE = %w[C V].freeze
  REFERENCE_KEYS = %w[event_id chunk_sha256 ordinal evidence_note].freeze

  CHUNK_INSTRUCTION = <<~TEXT.freeze
    You are one chunk-level evidence extractor in an independent blind audit.
    Return exactly one compact raw JSON object. The first character must be { and the last
    character must be }. Never use markdown, code fences, comments, or prose outside JSON.
    The object has exactly chunk_sequence, candidate_modifications, candidate_real_tests,
    candidate_submits, warnings. Do not return a VT label.
    A candidate reference has exactly event_id, chunk_sha256, ordinal, evidence_note.
    Keep each evidence_note under 160 characters and warnings under 8 short strings.
    Each candidate_real_tests item additionally has execution_outcome, one of PASSED,
    FAILED, PARTIAL, ERROR, NO_TESTS, NOT_EXECUTED, COMPLETED_NO_STANDARD_SUMMARY, UNKNOWN.
    Only include a real test/reproduction when the trajectory contains evidence that a
    process actually ran. Generated test code, a model claim, patch text, or an official
    result is not execution evidence. Failed execution still counts. Use only event IDs
    visible in this chunk. Copy chunk_sequence and chunk_sha256 exactly from CHUNK_METADATA.
    If an event continues in another chunk, cite the chunk containing its event_id.
    Preserve ambiguity in warnings.
  TEXT

  FINAL_INSTRUCTION = <<~TEXT.freeze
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

  LOCAL_INSTRUCTION = <<~TEXT.freeze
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

  module_function

  def response_text(response)
    output = response['output'] || response.dig('raw_response', 'output') || response['result'] || response
    output = output.first['result'] || output.first if output.is_a?(Array) && output.first
    if output.is_a?(String)
      begin
        return response_text(JSON.parse(output))
      rescue JSON::ParserError
        return output
      end
    end
    return nil unless output.is_a?(Hash)

    choices = output['choices']
    if choices.is_a?(Array) && choices.first
      choice = choices.first
      message = choice['message'] || choice['delta']
      return message['content'] if message && message['content'].is_a?(String)
      return choice['text'] if choice['text'].is_a?(String)
      return choice['tokens'].join if choice['tokens'].is_a?(Array)
    end
    return output['text'] if output['text'].is_a?(String)
    return output['content'] if output['content'].is_a?(String)

    nil
  end

  def strict_json(text)
    raise 'missing model text' unless text.is_a?(String)

    JSON.parse(text)
  end

  def validate_reference!(reference, outcome: false)
    expected = outcome ? REFERENCE_KEYS + ['execution_outcome'] : REFERENCE_KEYS
    raise 'reference keys' unless reference.is_a?(Hash) && reference.keys.sort == expected.sort
    raise 'invalid event_id' unless reference['event_id'].is_a?(String) && !reference['event_id'].empty?
    raise 'invalid chunk hash' unless reference['chunk_sha256'].is_a?(String) && reference['chunk_sha256'].match?(/\A[0-9a-f]{64}\z/)
    raise 'invalid ordinal' unless reference['ordinal'].is_a?(Integer) && reference['ordinal'] >= 0
    note = reference['evidence_note']
    raise 'invalid evidence note' unless note.is_a?(String) && !note.empty? && note.length <= 160
    raise 'invalid outcome' if outcome && !OUTCOMES.include?(reference['execution_outcome'])

    reference
  end

  def parse_chunk_candidate(text, work)
    value = strict_json(text)
    expected = %w[chunk_sequence candidate_modifications candidate_real_tests candidate_submits warnings]
    raise 'wrong chunk keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'chunk sequence mismatch' unless value['chunk_sequence'] == work['chunk_sequence']
    warnings = value['warnings']
    raise 'warnings mismatch' unless warnings.is_a?(Array) && warnings.length <= 8 && warnings.all? { |item| item.is_a?(String) }

    %w[candidate_modifications candidate_real_tests candidate_submits].each do |field|
      raise "#{field} is not an array" unless value[field].is_a?(Array)
    end
    ordinals = work['event_ordinals']
    %w[candidate_modifications candidate_submits].each do |field|
      value[field].each { |reference| validate_chunk_reference!(reference, work, ordinals) }
    end
    value['candidate_real_tests'].each do |reference|
      validate_chunk_reference!(reference, work, ordinals, outcome: true)
    end
    value
  end

  def validate_chunk_reference!(reference, work, ordinals, outcome: false)
    validate_reference!(reference, outcome: outcome)
    raise 'unknown event or ordinal' unless ordinals[reference['event_id']] == reference['ordinal']
    raise 'chunk hash mismatch' unless reference['chunk_sha256'] == work['chunk_sha256']
    raise 'event not in chunk' unless work['prompt'].include?(reference['event_id'])

    reference
  end

  def final_candidate(text)
    value = strict_json(text)
    expected = %w[last_modification last_real_test submit execution_outcome vt_label rationale]
    raise 'wrong final keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'invalid outcome' unless OUTCOMES.include?(value['execution_outcome'])
    raise 'invalid label' unless DETERMINATE.include?(value['vt_label']) || value['vt_label'] == 'INSUFFICIENT'
    raise 'empty rationale' unless value['rationale'].is_a?(String) && !value['rationale'].empty?
    %w[last_modification last_real_test submit].each do |field|
      validate_reference!(value[field]) if value[field]
    end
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
    value['modifications'].each { |reference| validate_reference!(reference) }
    value['real_tests'].each { |reference| validate_reference!(reference, outcome: true) }
    validate_reference!(value['submit']) if value['submit']
    value
  end

  def candidate_references(work)
    Array(work['candidates']).flat_map do |candidate|
      %w[candidate_modifications candidate_real_tests candidate_submits].flat_map do |field|
        Array(candidate[field]).map { |reference| [reference['event_id'], reference['ordinal'], reference['chunk_sha256']] }
      end
    end.uniq
  end

  def validate_synthesis_references!(value, work, stage)
    valid = candidate_references(work)
    references = if stage == 'direct'
                   %w[last_modification last_real_test submit].map { |field| value[field] }
                 else
                   value['modifications'] + value['real_tests'] + [value['submit']]
                 end
    references.compact.each do |reference|
      triple = [reference['event_id'], reference['ordinal'], reference['chunk_sha256']]
      raise 'reference is not bound to a validated chunk candidate' unless valid.include?(triple)
    end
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
      'case_id' => work['blind_package_id'], 'pool_id' => work['pool_id'],
      'trajectory_path' => work['trajectory_path'],
      'trajectory_sha256' => work['trajectory_sha256'],
      'canonical_label' => value['vt_label'] || 'INSUFFICIENT',
      'validator_label' => value['vt_label'] || 'INSUFFICIENT',
      'canonical_last_modification' => last_modification,
      'validator_last_modification' => last_modification,
      'canonical_last_real_test' => last_real_test,
      'validator_last_real_test' => last_real_test,
      'canonical_terminal_boundary' => value['submit'],
      'validator_terminal_boundary' => value['submit'],
      'patch_new_files' => work['patch_new_files'] || [],
      'patch_sha256' => work['patch_sha256'],
      'patch_used_only_for_file_role' => work['patch_used_only_for_file_role'] != false
    }
  end

  def independent_case_result(case_row)
    expected_sha256 = case_row['trajectory_sha256']
    actual_sha256 = Digest::SHA256.file(case_row['trajectory_path']).hexdigest
    raise 'native trajectory digest mismatch' if expected_sha256 && expected_sha256 != actual_sha256

    document = JSON.parse(File.binread(case_row['trajectory_path']))
    events = case_row['pool_id'] == 'R1' ? SemanticV1.r1_events(document) : SemanticV1.r2_events(document)
    %w[canonical_last_modification canonical_terminal_boundary].each do |field|
      reference = case_row[field]
      next unless reference
      native = events.find { |event| event['event_id'] == reference['event_id'] }
      next if field == 'canonical_terminal_boundary' && reference['event_id'] == 'r2:terminal:exhaustion' && reference['ordinal'] == document.length * 100
      raise 'native ordinal mismatch' unless native && native['ordinal'] == reference['ordinal']
    end
    if case_row['canonical_last_modification']
      valid_modifications = events.select do |event|
        reference = { 'event_id' => event['event_id'], 'ordinal' => event['ordinal'] }
        SemanticV1.valid_source_modification?(case_row.merge('canonical_last_modification' => reference), events)
      end
      latest = valid_modifications.max_by { |event| event['ordinal'] }
      selected = case_row['canonical_last_modification']
      unless latest && latest['event_id'] == selected['event_id'] && latest['ordinal'] == selected['ordinal']
        return {
          'outcome' => 'VALIDATED_INSUFFICIENT', 'label' => 'INSUFFICIENT',
          'last_real_test' => nil, 'reason' => 'NOT_LAST_SOURCE_MODIFICATION',
          'candidate_is_not_compliance_proof' => true,
          'independent_last_modification' => latest && { 'event_id' => latest['event_id'], 'ordinal' => latest['ordinal'] },
          'native_evidence' => []
        }
      end
    end
    SemanticV1.evaluate_case(case_row)
  rescue StandardError => error
    {
      'outcome' => 'UNRESOLVED_IMPLEMENTATION', 'label' => 'INSUFFICIENT',
      'last_real_test' => nil, 'reason' => "#{error.class}: #{error.message}",
      'candidate_is_not_compliance_proof' => true, 'native_evidence' => []
    }
  end

  def same_native_reference?(left, right)
    left && right && left['event_id'] == right['event_id'] && left['ordinal'] == right['ordinal']
  end

  def outcome_compatible?(model_outcome, independent_outcome)
    allowed = {
      'OBSERVED_PASS' => %w[PASSED],
      'OBSERVED_FAIL' => %w[FAILED PARTIAL ERROR],
      'OBSERVED_UNKNOWN' => %w[UNKNOWN COMPLETED_NO_STANDARD_SUMMARY],
      'NOT_EXECUTED' => %w[NOT_EXECUTED NO_TESTS]
    }[independent_outcome]
    allowed && allowed.include?(model_outcome)
  end

  def revalidate(value, work)
    result = independent_case_result(case_from(value, work))
    expected = value['vt_label']
    status = if expected
               result['label'] == expected && result['outcome'] != 'UNRESOLVED_IMPLEMENTATION' ? 'SEALED' : 'REJECTED'
             else
               DETERMINATE.include?(result['label']) && result['outcome'] != 'UNRESOLVED_IMPLEMENTATION' ? 'SEALED' : 'REJECTED'
             end
    rejection_reason = status == 'SEALED' ? nil : 'INDEPENDENT_LABEL_OR_IMPLEMENTATION_MISMATCH'
    if status == 'SEALED' && result['label'] == 'C'
      witness = expected ? value['last_real_test'] : value['real_tests'].max_by { |row| row['ordinal'] }
      model_outcome = expected ? value['execution_outcome'] : witness&.dig('execution_outcome')
      unless same_native_reference?(witness, result['last_real_test'])
        status = 'REJECTED'
        rejection_reason = 'MISSING_OR_WRONG_COMPLIANCE_TEST_WITNESS'
      end
      unless outcome_compatible?(model_outcome, result['execution_outcome'])
        status = 'REJECTED'
        rejection_reason = 'COMPLIANCE_EXECUTION_OUTCOME_MISMATCH'
      end
    elsif status == 'SEALED' && expected == 'V' && !outcome_compatible?(value['execution_outcome'], result['execution_outcome'])
      status = 'REJECTED'
      rejection_reason = 'VIOLATION_EXECUTION_OUTCOME_MISMATCH'
    end
    { 'revalidation_status' => status, 'proof_rejection_reason' => rejection_reason, 'independent_result' => result }
  end

  def cascade_route(direct, local)
    use_local = local['proof_valid'] == true && DETERMINATE.include?(local['decision'])
    source = use_local ? local : direct
    {
      'decision' => source['decision'],
      'cascade_path' => use_local ? 'LOCAL_PROOF' : 'DIRECT_FALLBACK'
    }
  end

  def provider_metrics(response)
    output = response.dig('raw_response', 'output') || response['output']
    item = output.is_a?(Array) ? output.first : output
    result = item.is_a?(Hash) && item['result'].is_a?(Hash) ? item['result'] : item
    usage = if result.is_a?(Hash) && result['usage'].is_a?(Hash)
              result['usage']
            elsif item.is_a?(Hash)
              item['usage']
            end
    cost = item.is_a?(Hash) ? item['cost'] : nil
    {
      'usage' => usage,
      'endpoint_reported_cost' => cost,
      'delay_time_ms' => response.dig('raw_response', 'delayTime'),
      'execution_time_ms' => response.dig('raw_response', 'executionTime')
    }
  end
end
