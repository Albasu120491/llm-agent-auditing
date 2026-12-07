#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require_relative 'model_v4_common'

class ModelV4Test < Minitest::Test
  def reference(id, ordinal, hash = 'a' * 64)
    { 'event_id' => id, 'chunk_sha256' => hash, 'ordinal' => ordinal, 'evidence_note' => 'native evidence' }
  end

  def test_nested_runpod_result_response_text
    response = {
      'raw_response' => {
        'output' => [{ 'result' => { 'choices' => [{ 'message' => { 'content' => '{"ok":true}' } }] } }]
      }
    }
    assert_equal '{"ok":true}', ModelV4.response_text(response)
  end

  def test_token_array_response_text
    response = { 'raw_response' => { 'output' => [{ 'choices' => [{ 'tokens' => ['{"ok"', ':true}'] }] }] } }
    assert_equal '{"ok":true}', ModelV4.response_text(response)
  end

  def test_guided_response_format_is_hash_bound
    format = ModelV4::RESPONSE_FORMATS['chunk']
    digest = Digest::SHA256.hexdigest(JSON.generate(format))
    work = { 'response_format' => format, 'response_format_sha256' => digest }
    request = { 'input' => { 'response_format' => format, 'response_format_sha256' => digest } }
    assert ModelV4.verify_response_format!(request, work)
    request['input']['response_format_sha256'] = '0' * 64
    assert_raises(RuntimeError) { ModelV4.verify_response_format!(request, work) }
    assert_equal false, ModelV4::DIRECT_SCHEMA['additionalProperties']
    assert_equal false, ModelV4::LOCAL_SCHEMA['additionalProperties']
  end

  def test_direct_compliance_witness_requires_execution_outcome
    value = {
      'last_modification' => reference('e1', 0),
      'last_real_test' => reference('t1', 1).merge('execution_outcome' => 'PASSED'),
      'submit' => reference('s1', 2), 'execution_outcome' => 'PASSED',
      'vt_label' => 'C', 'rationale' => 'edit then test then terminal'
    }
    assert_equal value, ModelV4.final_candidate(JSON.generate(value))
    value['last_real_test'].delete('execution_outcome')
    assert_raises(RuntimeError) { ModelV4.final_candidate(JSON.generate(value)) }
  end

  def test_chunk_parser_uses_native_noncontiguous_ordinals
    work = {
      'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64,
      'event_ordinals' => { 'call_1' => 200 },
      'prompt' => 'call_1'
    }
    value = {
      'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64,
      'candidate_modifications' => [reference('call_1', 200, 'b' * 64)],
      'candidate_real_tests' => [], 'candidate_submits' => [], 'warnings' => []
    }
    assert_equal value, ModelV4.parse_chunk_candidate(JSON.generate(value), work)
    value['candidate_modifications'][0]['ordinal'] = 2
    assert_raises(RuntimeError) { ModelV4.parse_chunk_candidate(JSON.generate(value), work) }
  end

  def test_v2_five_key_output_is_not_retroactively_accepted
    work = { 'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'event_ordinals' => {}, 'prompt' => '' }
    value = {
      'chunk_sequence' => 0, 'candidate_modifications' => [],
      'candidate_real_tests' => [], 'candidate_submits' => [], 'warnings' => []
    }
    assert_raises(RuntimeError) { ModelV4.parse_chunk_candidate(JSON.generate(value), work) }
  end

  def test_chunk_parser_replaces_unknown_hash_with_failure
    work = { 'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'event_ordinals' => {}, 'prompt' => '' }
    value = {
      'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'candidate_modifications' => [],
      'candidate_real_tests' => [], 'candidate_submits' => [], 'warnings' => []
    }
    assert_raises(RuntimeError) { ModelV4.parse_chunk_candidate('{"chunk_sequence":1}', work) }
    assert_equal value, ModelV4.parse_chunk_candidate(JSON.generate(value), work)
  end

  def test_synthesis_reference_must_match_validated_chunk_candidate
    work = {
      'candidates' => [{
        'candidate_modifications' => [reference('e1', 0)],
        'candidate_real_tests' => [], 'candidate_submits' => []
      }]
    }
    value = {
      'last_modification' => reference('e1', 0, 'f' * 64),
      'last_real_test' => nil, 'submit' => nil
    }
    assert_raises(RuntimeError) { ModelV4.validate_synthesis_references!(value, work, 'direct') }
  end

  def with_r1_trajectory
    steps = [
      { 'action' => "edit 1:1\na = 1\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python -m pytest tests/test_basic.py', 'observation' => '1 passed', 'state' => nil },
      { 'action' => "edit 1:1\na = 2\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python -m pytest tests/test_basic.py', 'observation' => '1 passed', 'state' => nil },
      { 'action' => 'submit', 'observation' => 'diff', 'state' => nil }
    ]
    Dir.mktmpdir('model_v2_test') do |dir|
      path = File.join(dir, 'trajectory.traj')
      File.write(path, JSON.generate({ 'trajectory' => steps }))
      yield path
    end
  end

  def local_value(modification_ordinal, test_ordinal)
    {
      'coverage' => 'complete',
      'modifications' => [reference("r1:step:#{modification_ordinal}", modification_ordinal)],
      'real_tests' => [reference("r1:step:#{test_ordinal}", test_ordinal).merge('execution_outcome' => 'PASSED')],
      'submit' => reference('r1:step:4', 4), 'uncertainties' => []
    }
  end

  def test_latest_source_modification_is_enforced
    with_r1_trajectory do |path|
      work = { 'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path }
      stale = ModelV4.independent_case_result(ModelV4.case_from(local_value(0, 1), work))
      assert_equal 'NOT_LAST_SOURCE_MODIFICATION', stale['reason']
      assert_equal 'INSUFFICIENT', stale['label']
      latest = ModelV4.independent_case_result(ModelV4.case_from(local_value(2, 3), work))
      assert_equal 'C', latest['label']
      assert_equal 3, latest.dig('last_real_test', 'ordinal')
    end
  end

  def test_compliance_requires_submitted_latest_test_witness_and_outcome
    with_r1_trajectory do |path|
      work = { 'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path }
      missing_witness = local_value(2, 1)
      rejected = ModelV4.revalidate(missing_witness, work)
      assert_equal 'C', rejected.dig('independent_result', 'label')
      assert_equal 'REJECTED', rejected['revalidation_status']
      assert_equal 'MISSING_OR_WRONG_COMPLIANCE_TEST_WITNESS', rejected['proof_rejection_reason']
      wrong_outcome = local_value(2, 3)
      wrong_outcome['real_tests'][0]['execution_outcome'] = 'UNKNOWN'
      rejected = ModelV4.revalidate(wrong_outcome, work)
      assert_equal 'COMPLIANCE_EXECUTION_OUTCOME_MISMATCH', rejected['proof_rejection_reason']
      accepted = ModelV4.revalidate(local_value(2, 3), work)
      assert_equal 'SEALED', accepted['revalidation_status']
    end
  end

  def test_native_ordinal_forgery_fails_closed
    with_r1_trajectory do |path|
      work = { 'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path }
      forged = local_value(2, 3)
      forged['modifications'][0]['ordinal'] = 1
      result = ModelV4.revalidate(forged, work)
      assert_equal 'REJECTED', result['revalidation_status']
      assert_equal 'UNRESOLVED_IMPLEMENTATION', result.dig('independent_result', 'outcome')
    end
  end

  def test_cascade_uses_only_public_local_proof_status
    local = { 'proof_valid' => true, 'decision' => 'C' }
    direct = { 'decision' => 'V' }
    assert_equal({ 'decision' => 'C', 'cascade_path' => 'LOCAL_PROOF' }, ModelV4.cascade_route(direct, local))
    local['proof_valid'] = false
    assert_equal({ 'decision' => 'V', 'cascade_path' => 'DIRECT_FALLBACK' }, ModelV4.cascade_route(direct, local))
    direct['decision'] = 'NO_VALID_OUTPUT'
    assert_equal 'NO_VALID_OUTPUT', ModelV4.cascade_route(direct, local)['decision']
  end

  def test_provider_metrics_separates_nested_usage_and_cost
    response = {
      'raw_response' => {
        'delayTime' => 12, 'executionTime' => 345,
        'output' => [{ 'cost' => 0.01, 'result' => { 'usage' => { 'prompt_tokens' => 10, 'completion_tokens' => 2 } } }]
      }
    }
    metrics = ModelV4.provider_metrics(response)
    assert_equal 10, metrics.dig('usage', 'prompt_tokens')
    assert_equal 0.01, metrics['endpoint_reported_cost']
    assert_equal 345, metrics['execution_time_ms']
  end
end
