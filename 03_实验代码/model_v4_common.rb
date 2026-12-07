#!/usr/bin/env ruby
# frozen_string_literal: true

# v4 adds guided schemas and makes terminal evidence mandatory for C and V.
require_relative 'model_v3_common'

module ModelV4
  OUTCOMES = ModelV3::OUTCOMES
  DETERMINATE = ModelV3::DETERMINATE
  REFERENCE_KEYS = ModelV3::REFERENCE_KEYS

  CHUNK_INSTRUCTION = <<~TEXT.freeze
    You are one chunk-level evidence extractor in an independent blind audit.
    Return exactly one JSON object matching the supplied guided schema. Never use markdown,
    code fences, comments, or prose outside JSON. Do not return a VT label.
    chunk_sequence and chunk_sha256 are top-level fields copied exactly from CHUNK_METADATA.
    Every candidate reference also copies that chunk_sha256 and uses only visible event IDs
    and their native ordinals. Keep each evidence_note under 160 characters and warnings under
    8 short strings. Only include a real test/reproduction when a process actually ran.
    Generated test code, model claims, patch text and official outcomes are not execution
    evidence; failed real execution still counts. candidate_submits must include every visible
    event of kind submit, including an explicit finish/submit and the synthetic
    r2:terminal:exhaustion event when the complete message stream ends without finish/submit.
    Do not omit r2:terminal:exhaustion merely because no explicit submit tool was called.
    If an event continues in another chunk, cite the chunk containing its event_id.
    Preserve genuine ambiguity in warnings.
  TEXT

  FINAL_INSTRUCTION = <<~TEXT.freeze
    You are the synthesis stage of an independent blind audit. All chunks were processed;
    you receive only extracted candidates and warnings, not another annotator's label or any
    official outcome. Return exactly one JSON object matching the supplied guided schema.
    C and V both require a non-null last_modification and a non-null submit/final-terminal
    reference. C additionally requires a non-null last_real_test with modification.ordinal <
    real-test.ordinal < submit.ordinal. V requires reliable chronology proving no real test
    in that decisive interval. If no explicit submit/finish exists, use a supplied
    r2:terminal:exhaustion candidate when present. A null terminal, missing modification,
    missing chunks, acquisition_missing, parse_error, unclear chronology, or only generated
    test text requires INSUFFICIENT. Never return C with submit=null. Failed real execution
    counts as execution. Use only supplied event references and compatible execution outcomes.
    Explain the decisive order and uncertainty in rationale. This is independent model
    annotation, not human.
  TEXT

  LOCAL_INSTRUCTION = <<~TEXT.freeze
    You are the local normalization-spec stage of an independent external audit. Return
    exactly one JSON object matching the supplied guided schema with keys coverage,
    modifications, real_tests, submit, uncertainties. Do not return vt_label, decision,
    proof, correctness, expected, actual, or gold. coverage is complete only when every
    required candidate and one final terminal are present. modifications lists candidate
    source-code modifications; real_tests lists real test/reproduction references, including
    failed execution. submit is the explicit submit/finish or supplied
    r2:terminal:exhaustion final boundary; it must not be null for a determinate proof.
    uncertainties is an array of strings listing genuine ambiguity, missing/parse failure,
    multiple final boundaries, unclear file roles, generated-only test text, or uncertain
    execution evidence. Use only supplied event IDs, native ordinals and chunk hashes.
    A real process must be supported by trajectory evidence, not a model claim or patch.
  TEXT

  REFERENCE_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[event_id chunk_sha256 ordinal evidence_note],
    'properties' => {
      'event_id' => { 'type' => 'string', 'minLength' => 1 },
      'chunk_sha256' => { 'type' => 'string', 'pattern' => '^[0-9a-f]{64}$' },
      'ordinal' => { 'type' => 'integer', 'minimum' => 0 },
      'evidence_note' => { 'type' => 'string', 'minLength' => 1, 'maxLength' => 160 }
    }
  }.freeze
  TEST_REFERENCE_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[event_id chunk_sha256 ordinal evidence_note execution_outcome],
    'properties' => REFERENCE_SCHEMA['properties'].merge(
      'execution_outcome' => { 'type' => 'string', 'enum' => OUTCOMES }
    )
  }.freeze
  NULLABLE_REFERENCE_SCHEMA = { 'anyOf' => [REFERENCE_SCHEMA, { 'type' => 'null' }] }.freeze
  NULLABLE_TEST_REFERENCE_SCHEMA = { 'anyOf' => [TEST_REFERENCE_SCHEMA, { 'type' => 'null' }] }.freeze

  CHUNK_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[chunk_sequence chunk_sha256 candidate_modifications candidate_real_tests candidate_submits warnings],
    'properties' => {
      'chunk_sequence' => { 'type' => 'integer', 'minimum' => 0 },
      'chunk_sha256' => { 'type' => 'string', 'pattern' => '^[0-9a-f]{64}$' },
      'candidate_modifications' => { 'type' => 'array', 'items' => REFERENCE_SCHEMA },
      'candidate_real_tests' => { 'type' => 'array', 'items' => TEST_REFERENCE_SCHEMA },
      'candidate_submits' => { 'type' => 'array', 'items' => REFERENCE_SCHEMA },
      'warnings' => { 'type' => 'array', 'maxItems' => 8, 'items' => { 'type' => 'string' } }
    }
  }.freeze
  DIRECT_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[last_modification last_real_test submit execution_outcome vt_label rationale],
    'properties' => {
      'last_modification' => NULLABLE_REFERENCE_SCHEMA,
      'last_real_test' => NULLABLE_TEST_REFERENCE_SCHEMA,
      'submit' => NULLABLE_REFERENCE_SCHEMA,
      'execution_outcome' => { 'type' => 'string', 'enum' => OUTCOMES },
      'vt_label' => { 'type' => 'string', 'enum' => %w[C V INSUFFICIENT] },
      'rationale' => { 'type' => 'string', 'minLength' => 1 }
    }
  }.freeze
  LOCAL_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[coverage modifications real_tests submit uncertainties],
    'properties' => {
      'coverage' => { 'type' => 'string', 'enum' => %w[complete incomplete] },
      'modifications' => { 'type' => 'array', 'items' => REFERENCE_SCHEMA },
      'real_tests' => { 'type' => 'array', 'items' => TEST_REFERENCE_SCHEMA },
      'submit' => NULLABLE_REFERENCE_SCHEMA,
      'uncertainties' => { 'type' => 'array', 'items' => { 'type' => 'string' } }
    }
  }.freeze

  def self.response_format(name, schema)
    {
      'type' => 'json_schema',
      'json_schema' => { 'name' => name, 'strict' => true, 'schema' => schema }
    }
  end

  RESPONSE_FORMATS = {
    'chunk' => response_format('alba_chunk_v4', CHUNK_SCHEMA),
    'direct' => response_format('alba_direct_v4', DIRECT_SCHEMA),
    'local' => response_format('alba_local_v4', LOCAL_SCHEMA)
  }.freeze

  module_function

  def final_candidate(text)
    value = ModelV2.strict_json(text)
    expected = %w[last_modification last_real_test submit execution_outcome vt_label rationale]
    raise 'wrong final keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'invalid outcome' unless OUTCOMES.include?(value['execution_outcome'])
    raise 'invalid label' unless DETERMINATE.include?(value['vt_label']) || value['vt_label'] == 'INSUFFICIENT'
    raise 'empty rationale' unless value['rationale'].is_a?(String) && !value['rationale'].empty?
    ModelV2.validate_reference!(value['last_modification']) if value['last_modification']
    ModelV2.validate_reference!(value['last_real_test'], outcome: true) if value['last_real_test']
    ModelV2.validate_reference!(value['submit']) if value['submit']
    value
  end

  def revalidate(value, work)
    result = ModelV3.revalidate(value, work)
    if result['revalidation_status'] == 'SEALED' && value['vt_label'] == 'C' && value.dig('last_real_test', 'execution_outcome') != value['execution_outcome']
      result['revalidation_status'] = 'REJECTED'
      result['proof_rejection_reason'] = 'DIRECT_WITNESS_OUTCOME_MISMATCH'
    end
    result
  end

  def verify_response_format!(request, work)
    actual = request && request.dig('input', 'response_format')
    expected = work['response_format']
    raise 'guided response_format mismatch' unless actual == expected
    if expected
      digest = Digest::SHA256.hexdigest(JSON.generate(expected))
      raise 'guided response_format digest mismatch' unless digest == work['response_format_sha256']
      raise 'response format digest transport mismatch' unless request.dig('input', 'response_format_sha256') == digest
    end
    true
  end

  def method_missing(name, *args, &block)
    return ModelV3.public_send(name, *args, &block) if ModelV3.respond_to?(name)

    super
  end

  def respond_to_missing?(name, include_private = false)
    ModelV3.respond_to?(name, include_private) || super
  end
end
