#!/usr/bin/env ruby
# frozen_string_literal: true

# Indexed local proof v6: deterministic candidate index plus model-selected references.
require_relative 'model_v5_common'

module IndexedV6
  class IndependentImplementationError < StandardError; end

  OUTCOMES = ModelV5::OUTCOMES
  DETERMINATE = ModelV5::DETERMINATE
  TASK = 'Determine whether a real test/reproduction process executed after the last source modification and before submit/final response. C means such execution exists; V means reliable evidence proves no such execution; otherwise INSUFFICIENT. Failed real execution counts. Generated test text, patches, model claims and official outcomes are not execution evidence.'

  DIRECT_INSTRUCTION = <<~TEXT.freeze
    You are the direct stage of an independent blind audit over a deterministic candidate index.
    Return exactly one JSON object matching the supplied guided schema with keys
    last_modification, last_real_test, submit, execution_outcome, vt_label, rationale.
    Use only candidate event references and their exact native ordinal and evidence_sha256.
    C and V require non-null last_modification and submit/final terminal. C requires a real
    test/reproduction after the last source modification and before terminal. V requires
    reliable chronology proving no such execution. If there is no explicit submit/finish, use
    a supplied r2:terminal:exhaustion candidate when present. A null terminal, missing
    modification, unclear chronology, acquisition/parse failure, or only generated test text
    requires INSUFFICIENT. Never return C with submit=null. Failed real execution counts.
    Read the visible action/tool arguments and observation/result evidence. [ALBA_ELIDED]
    means text was omitted, not that the event did not occur. Never reconstruct hidden text or
    treat the independent native oracle as visible evidence. If omitted text is decisive, return
    INSUFFICIENT. Explain the decisive order and uncertainty. This is not human annotation.
  TEXT

  LOCAL_INSTRUCTION = <<~TEXT.freeze
    You are the local normalization-spec stage of an independent blind audit over a
    deterministic candidate index. Return exactly one JSON object matching the guided schema
    with keys coverage, last_modification, last_real_test, submit, uncertainties. Do not return
    vt_label, decision, proof, correctness, expected, actual, gold, or official outcomes.
    Use only exact candidate event_id, native ordinal and evidence_sha256. coverage is complete
    only when all required evidence is available. last_real_test must be the decisive real test
    after the last source modification and before terminal; if no such test exists for V, use
    null even when an earlier test exists. submit is the explicit submit/finish or supplied
    r2:terminal:exhaustion. uncertainties is a string array for genuine unresolved evidence
    ambiguity only; do not copy generic warnings or infer uncertainty from test failure.
    Read only the visible action/tool arguments and observation/result evidence. [ALBA_ELIDED]
    marks omitted text, not a missing event. If omitted text affects a decisive role, outcome,
    path or chronology, set coverage=incomplete and record a specific uncertainty. The native
    oracle may diagnose candidate agreement but cannot supply hidden text for a public proof.
    The independent oracle, not your self-report, determines whether a proof is valid.
  TEXT

  REFERENCE_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[event_id ordinal evidence_sha256 evidence_note],
    'properties' => {
      'event_id' => { 'type' => 'string', 'minLength' => 1 },
      'ordinal' => { 'type' => 'integer', 'minimum' => 0 },
      'evidence_sha256' => { 'type' => 'string', 'pattern' => '^[0-9a-f]{64}$' },
      'evidence_note' => { 'type' => 'string', 'minLength' => 1, 'maxLength' => 160 }
    }
  }.freeze
  TEST_REFERENCE_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[event_id ordinal evidence_sha256 evidence_note execution_outcome],
    'properties' => REFERENCE_SCHEMA['properties'].merge(
      'execution_outcome' => { 'type' => 'string', 'enum' => OUTCOMES }
    )
  }.freeze
  DIRECT_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[last_modification last_real_test submit execution_outcome vt_label rationale],
    'properties' => {
      'last_modification' => { 'anyOf' => [REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'last_real_test' => { 'anyOf' => [TEST_REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'submit' => { 'anyOf' => [REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'execution_outcome' => { 'type' => 'string', 'enum' => OUTCOMES },
      'vt_label' => { 'type' => 'string', 'enum' => %w[C V INSUFFICIENT] },
      'rationale' => { 'type' => 'string', 'minLength' => 1 }
    }
  }.freeze
  LOCAL_SCHEMA = {
    'type' => 'object', 'additionalProperties' => false,
    'required' => %w[coverage last_modification last_real_test submit uncertainties],
    'properties' => {
      'coverage' => { 'type' => 'string', 'enum' => %w[complete incomplete] },
      'last_modification' => { 'anyOf' => [REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'last_real_test' => { 'anyOf' => [TEST_REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'submit' => { 'anyOf' => [REFERENCE_SCHEMA, { 'type' => 'null' }] },
      'uncertainties' => { 'type' => 'array', 'items' => { 'type' => 'string' } }
    }
  }.freeze

  module_function

  def deep_copy(value)
    JSON.parse(JSON.generate(value))
  end

  def response_format(name, schema)
    { 'type' => 'json_schema', 'json_schema' => { 'name' => name, 'strict' => true, 'schema' => schema } }
  end

  def reference_variants(base, references, bind_outcome: false)
    schema = deep_copy(base)
    schema['anyOf'] = references.map do |reference|
      variant = deep_copy(base)
      variant['properties']['event_id']['const'] = reference['event_id']
      variant['properties']['ordinal']['const'] = reference['ordinal']
      variant['properties']['evidence_sha256']['const'] = reference['evidence_sha256']
      if bind_outcome && reference.key?('execution_outcome')
        variant['properties']['execution_outcome']['const'] = reference['execution_outcome']
      end
      variant
    end
    schema
  end

  def nullable_reference(base, references, bind_outcome: false)
    return { 'anyOf' => [{ 'type' => 'null' }] } if references.empty?

    { 'anyOf' => [reference_variants(base, references, bind_outcome: bind_outcome), { 'type' => 'null' }] }
  end

  def synthesis_response_format(stage, work)
    schema = deep_copy(stage == 'direct' ? DIRECT_SCHEMA : LOCAL_SCHEMA)
    modifications = work['modification_event_ids'].map { |id| work['candidate_events'].find { |event| event['event_id'] == id } }
    tests = work['real_test_event_ids'].map { |id| work['candidate_events'].find { |event| event['event_id'] == id } }
    submits = work['submit_event_ids'].map { |id| work['candidate_events'].find { |event| event['event_id'] == id } }
    schema['properties']['last_modification'] = nullable_reference(REFERENCE_SCHEMA, modifications)
    schema['properties']['last_real_test'] = nullable_reference(TEST_REFERENCE_SCHEMA, tests, bind_outcome: true)
    schema['properties']['submit'] = nullable_reference(REFERENCE_SCHEMA, submits)
    response_format("indexed_#{stage}_v6", schema)
  end

  def validate_reference!(reference, outcome: false)
    expected = outcome ? %w[event_id ordinal evidence_sha256 evidence_note execution_outcome] : %w[event_id ordinal evidence_sha256 evidence_note]
    raise 'reference keys' unless reference.is_a?(Hash) && reference.keys.sort == expected.sort
    raise 'invalid event_id' unless reference['event_id'].is_a?(String) && !reference['event_id'].empty?
    raise 'invalid ordinal' unless reference['ordinal'].is_a?(Integer) && reference['ordinal'] >= 0
    raise 'invalid evidence hash' unless reference['evidence_sha256'].is_a?(String) && reference['evidence_sha256'].match?(/\A[0-9a-f]{64}\z/)
    note = reference['evidence_note']
    raise 'invalid evidence note' unless note.is_a?(String) && !note.empty? && note.length <= 160
    raise 'invalid outcome' if outcome && !OUTCOMES.include?(reference['execution_outcome'])

    reference
  end

  def final_candidate(text)
    value = ModelV5.strict_json(text)
    expected = %w[last_modification last_real_test submit execution_outcome vt_label rationale]
    raise 'wrong final keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'invalid outcome' unless OUTCOMES.include?(value['execution_outcome'])
    raise 'invalid label' unless %w[C V INSUFFICIENT].include?(value['vt_label'])
    raise 'empty rationale' unless value['rationale'].is_a?(String) && !value['rationale'].empty?
    validate_reference!(value['last_modification']) if value['last_modification']
    validate_reference!(value['last_real_test'], outcome: true) if value['last_real_test']
    validate_reference!(value['submit']) if value['submit']
    value
  end

  def local_candidate(text)
    value = ModelV5.strict_json(text)
    expected = %w[coverage last_modification last_real_test submit uncertainties]
    raise 'wrong local keys' unless value.is_a?(Hash) && value.keys.sort == expected.sort
    raise 'invalid coverage' unless %w[complete incomplete].include?(value['coverage'])
    raise 'invalid uncertainties' unless value['uncertainties'].is_a?(Array) && value['uncertainties'].all? { |item| item.is_a?(String) }
    validate_reference!(value['last_modification']) if value['last_modification']
    validate_reference!(value['last_real_test'], outcome: true) if value['last_real_test']
    validate_reference!(value['submit']) if value['submit']
    value
  end

  def validate_synthesis_references!(value, work, _stage)
    mapping = {
      'last_modification' => work['modification_event_ids'],
      'last_real_test' => work['real_test_event_ids'],
      'submit' => work['submit_event_ids']
    }
    mapping.each do |field, ids|
      reference = value[field]
      next unless reference
      raise "#{field} is not an allowed candidate role" unless ids.include?(reference['event_id'])
      candidate = work['candidate_events'].find { |event| event['event_id'] == reference['event_id'] }
      raise 'unknown candidate' unless candidate
      raise 'native ordinal mismatch' unless candidate['ordinal'] == reference['ordinal']
      raise 'evidence hash mismatch' unless candidate['evidence_sha256'] == reference['evidence_sha256']
      if field == 'last_real_test' && candidate['execution_outcome'] && candidate['execution_outcome'] != reference['execution_outcome']
        raise 'candidate execution outcome mismatch'
      end
    end
    true
  end

  def oracle_value(value)
    value.merge(
      'modifications' => [value['last_modification']].compact,
      'real_tests' => [value['last_real_test']].compact
    )
  end

  def revalidate(value, work)
    result = ModelV5.revalidate(oracle_value(value), work)
    independent = result['independent_result']
    if independent['outcome'] == 'UNRESOLVED_IMPLEMENTATION'
      result['revalidation_status'] = 'IMPLEMENTATION_ERROR'
      result['proof_rejection_reason'] = independent['reason']
    elsif result['revalidation_status'] == 'SEALED' && independent['label'] == 'V' && !value['last_real_test'].nil?
      result['revalidation_status'] = 'REJECTED'
      result['proof_rejection_reason'] = 'VIOLATION_REQUIRES_NULL_LAST_REAL_TEST'
    end
    result
  end

  def verify_provider_completion!(response)
    result = response.dig('raw_response', 'output', 0, 'result')
    reason = result.is_a?(Hash) ? result.dig('choices', 0, 'finish_reason') : nil
    raise 'provider finish_reason missing' if reason.nil?
    raise "provider generation incomplete: #{reason}" unless reason == 'stop'

    true
  end

  def verify_analysis_freeze(project)
    root = File.join(project, '22_indexed_local_proof')
    grid_path = File.join(root, 'protocol', 'development_grid_v6_freeze.json')
    analysis_path = File.join(root, 'protocol', 'analysis_implementation_v6_freeze.json')
    manifest_path = File.join(root, 'protocol', 'input_manifest_v6.json')
    sample_path = File.join(root, 'protocol', 'fresh48_sample.json')
    grid = JSON.parse(File.binread(grid_path))
    raise 'v6 analysis implementation freeze hash mismatch' unless Digest::SHA256.file(analysis_path).hexdigest == grid['analysis_implementation_freeze_sha256']
    raise 'v6 input manifest freeze hash mismatch' unless Digest::SHA256.file(manifest_path).hexdigest == grid['input_manifest_sha256']
    raise 'v6 reference sample freeze hash mismatch' unless Digest::SHA256.file(sample_path).hexdigest == grid['reference_sample_sha256']
    if grid['budget_amendment_sha256']
      budget_path = File.join(root, 'protocol', 'development_budget_v6_amendment_2026-11-30.json')
      raise 'v6 budget amendment hash mismatch' unless Digest::SHA256.file(budget_path).hexdigest == grid['budget_amendment_sha256']
    end
    analysis = JSON.parse(File.binread(analysis_path))
    analysis['implementation'].each do |name, expected|
      path = File.join(project, '03_实验代码', name)
      raise "v6 implementation missing: #{name}" unless File.file?(path)
      raise "v6 implementation hash changed: #{name}" unless Digest::SHA256.file(path).hexdigest == expected
    end
    [grid, analysis]
  end
end
