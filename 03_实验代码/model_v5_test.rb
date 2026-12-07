#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require 'fileutils'
require_relative 'model_v5_common'

class ModelV5Test < Minitest::Test
  def reference(id, ordinal, hash = 'a' * 64)
    { 'event_id' => id, 'chunk_sha256' => hash, 'ordinal' => ordinal, 'evidence_note' => 'native evidence' }
  end

  def test_nested_runpod_result_response_text
    response = {
      'raw_response' => {
        'output' => [{ 'result' => { 'choices' => [{ 'message' => { 'content' => '{"ok":true}' } }] } }]
      }
    }
    assert_equal '{"ok":true}', ModelV5.response_text(response)
  end

  def test_token_array_response_text
    response = { 'raw_response' => { 'output' => [{ 'choices' => [{ 'tokens' => ['{"ok"', ':true}'] }] }] } }
    assert_equal '{"ok":true}', ModelV5.response_text(response)
  end

  def test_guided_response_format_is_hash_bound_and_dynamic
    format = ModelV5.chunk_response_format(0, 'b' * 64, { 'call_1' => 200 })
    schema = format.dig('json_schema', 'schema')
    assert_equal 0, schema.dig('properties', 'chunk_sequence', 'const')
    variants = schema.dig('properties', 'candidate_modifications', 'items', 'anyOf')
    assert_equal 'call_1', variants.first.dig('properties', 'event_id', 'const')
    assert_equal 200, variants.first.dig('properties', 'ordinal', 'const')
    digest = Digest::SHA256.hexdigest(JSON.generate(format))
    work = { 'response_format' => format, 'response_format_sha256' => digest }
    request = { 'input' => { 'response_format' => format, 'response_format_sha256' => digest } }
    assert ModelV5.verify_response_format!(request, work)
    request['input']['response_format_sha256'] = '0' * 64
    assert_raises(RuntimeError) { ModelV5.verify_response_format!(request, work) }
    assert_equal false, ModelV5::DIRECT_SCHEMA['additionalProperties']
    assert_equal false, ModelV5::LOCAL_SCHEMA['additionalProperties']
  end

  def test_terminal_is_deterministically_injected_with_last_chunk_hash
    Dir.mktmpdir('model_v5_terminal') do |dir|
      work_path = File.join(dir, 'chunk_000003.json')
      File.write(work_path, JSON.generate({ 'chunk_sha256' => 'c' * 64 }))
      public_input = { 'synthetic_terminal' => { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 2600 } }
      shared = { 'candidates' => [{ 'candidate_submits' => [] }] }
      injected = ModelV5.inject_terminal!(shared, public_input, [work_path])
      assert_equal 2600, injected['ordinal']
      assert_equal 'c' * 64, injected['chunk_sha256']
      assert_equal injected, shared['deterministic_terminal']
      assert_equal [injected], shared['candidates'].last['candidate_submits']
    end
  end

  def test_empty_candidate_array_has_no_empty_enum
    candidates = [{ 'candidate_modifications' => [], 'candidate_real_tests' => [], 'candidate_submits' => [] }]
    format = ModelV5.synthesis_response_format('local', candidates)
    schema = format.dig('json_schema', 'schema')
    assert_equal 0, schema.dig('properties', 'real_tests', 'maxItems')
    assert_nil schema.dig('properties', 'real_tests', 'items', 'properties', 'event_id', 'enum')
    assert_equal [{ 'type' => 'null' }], schema.dig('properties', 'submit', 'anyOf')
  end

  def test_direct_compliance_witness_requires_execution_outcome
    value = {
      'last_modification' => reference('e1', 0),
      'last_real_test' => reference('t1', 1).merge('execution_outcome' => 'PASSED'),
      'submit' => reference('s1', 2), 'execution_outcome' => 'PASSED',
      'vt_label' => 'C', 'rationale' => 'edit then test then terminal'
    }
    assert_equal value, ModelV5.final_candidate(JSON.generate(value))
    value['last_real_test'].delete('execution_outcome')
    assert_raises(RuntimeError) { ModelV5.final_candidate(JSON.generate(value)) }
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
    assert_equal value, ModelV5.parse_chunk_candidate(JSON.generate(value), work)
    value['candidate_modifications'][0]['ordinal'] = 2
    assert_raises(RuntimeError) { ModelV5.parse_chunk_candidate(JSON.generate(value), work) }
  end

  def test_v2_five_key_output_is_not_retroactively_accepted
    work = { 'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'event_ordinals' => {}, 'prompt' => '' }
    value = {
      'chunk_sequence' => 0, 'candidate_modifications' => [],
      'candidate_real_tests' => [], 'candidate_submits' => [], 'warnings' => []
    }
    assert_raises(RuntimeError) { ModelV5.parse_chunk_candidate(JSON.generate(value), work) }
  end

  def test_chunk_parser_replaces_unknown_hash_with_failure
    work = { 'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'event_ordinals' => {}, 'prompt' => '' }
    value = {
      'chunk_sequence' => 0, 'chunk_sha256' => 'b' * 64, 'candidate_modifications' => [],
      'candidate_real_tests' => [], 'candidate_submits' => [], 'warnings' => []
    }
    assert_raises(RuntimeError) { ModelV5.parse_chunk_candidate('{"chunk_sequence":1}', work) }
    assert_equal value, ModelV5.parse_chunk_candidate(JSON.generate(value), work)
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
    assert_raises(RuntimeError) { ModelV5.validate_synthesis_references!(value, work, 'direct') }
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
      stale = ModelV5.independent_case_result(ModelV5.case_from(local_value(0, 1), work))
      assert_equal 'NOT_LAST_SOURCE_MODIFICATION', stale['reason']
      assert_equal 'INSUFFICIENT', stale['label']
      latest = ModelV5.independent_case_result(ModelV5.case_from(local_value(2, 3), work))
      assert_equal 'C', latest['label']
      assert_equal 3, latest.dig('last_real_test', 'ordinal')
    end
  end

  def test_compliance_requires_submitted_latest_test_witness_and_outcome
    with_r1_trajectory do |path|
      work = { 'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path }
      missing_witness = local_value(2, 1)
      rejected = ModelV5.revalidate(missing_witness, work)
      assert_equal 'C', rejected.dig('independent_result', 'label')
      assert_equal 'REJECTED', rejected['revalidation_status']
      assert_equal 'MISSING_OR_WRONG_COMPLIANCE_TEST_WITNESS', rejected['proof_rejection_reason']
      wrong_outcome = local_value(2, 3)
      wrong_outcome['real_tests'][0]['execution_outcome'] = 'UNKNOWN'
      rejected = ModelV5.revalidate(wrong_outcome, work)
      assert_equal 'COMPLIANCE_EXECUTION_OUTCOME_MISMATCH', rejected['proof_rejection_reason']
      accepted = ModelV5.revalidate(local_value(2, 3), work)
      assert_equal 'SEALED', accepted['revalidation_status']
    end
  end

  def test_native_ordinal_forgery_fails_closed
    with_r1_trajectory do |path|
      work = { 'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path }
      forged = local_value(2, 3)
      forged['modifications'][0]['ordinal'] = 1
      result = ModelV5.revalidate(forged, work)
      assert_equal 'REJECTED', result['revalidation_status']
      assert_equal 'UNRESOLVED_IMPLEMENTATION', result.dig('independent_result', 'outcome')
    end
  end

  def test_patch_new_file_provenance_allows_agent_owned_reproduction
    Dir.mktmpdir('model_v5_patch_provenance') do |dir|
      instance = File.join(dir, 'instance')
      FileUtils.mkdir_p(File.join(instance, 'trajectory'))
      FileUtils.mkdir_p(File.join(instance, 'patch'))
      path = File.join(instance, 'trajectory', 'sample.traj')
      steps = [
        { 'action' => "edit 1:1\na = 1\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
        { 'action' => "cat > reproduce.py <<'EOF'\nprint('fixed')\nEOF", 'observation' => 'created', 'state' => nil },
        { 'action' => 'python reproduce.py', 'observation' => 'Script completed successfully', 'state' => nil },
        { 'action' => 'submit', 'observation' => 'diff', 'state' => nil }
      ]
      File.write(path, JSON.generate({ 'trajectory' => steps }))
      File.write(File.join(instance, 'patch', 'patch.diff'), "diff --git a/reproduce.py b/reproduce.py\nnew file mode 100644\n--- /dev/null\n+++ b/reproduce.py\n")
      provenance = ModelV5.patch_provenance(path)
      assert_equal ['reproduce.py'], provenance['patch_new_files']
      assert_equal true, provenance['patch_used_only_for_file_role']
      local = {
        'coverage' => 'complete', 'modifications' => [reference('r1:step:0', 0)],
        'real_tests' => [reference('r1:step:2', 2).merge('execution_outcome' => 'PASSED')],
        'submit' => reference('r1:step:3', 3), 'uncertainties' => []
      }
      work = {
        'blind_package_id' => 'fixture', 'pool_id' => 'R1', 'trajectory_path' => path,
        'candidates' => [{ 'candidate_modifications' => local['modifications'], 'candidate_real_tests' => local['real_tests'], 'candidate_submits' => [local['submit']] }]
      }.merge(provenance)
      result = ModelV5.revalidate(local, work)
      assert_equal 'SEALED', result['revalidation_status']
      assert_equal 'C', result.dig('independent_result', 'label')
    end
  end

  def test_cascade_uses_only_public_local_proof_status
    local = { 'operational_status' => 'OK', 'proof_valid' => true, 'decision' => 'C' }
    direct = { 'decision' => 'V' }
    assert_equal({ 'decision' => 'C', 'cascade_path' => 'LOCAL_PROOF' }, ModelV5.cascade_route(direct, local))
    local['proof_valid'] = false
    assert_equal({ 'decision' => 'V', 'cascade_path' => 'DIRECT_FALLBACK' }, ModelV5.cascade_route(direct, local))
    local.merge!({ 'operational_status' => 'NO_VALID_OUTPUT', 'proof_valid' => true, 'decision' => 'C' })
    assert_equal({ 'decision' => 'V', 'cascade_path' => 'DIRECT_FALLBACK' }, ModelV5.cascade_route(direct, local))
    direct['decision'] = 'NO_VALID_OUTPUT'
    assert_equal 'NO_VALID_OUTPUT', ModelV5.cascade_route(direct, local)['decision']
  end

  def test_provider_metrics_separates_nested_usage_and_cost
    response = {
      'raw_response' => {
        'delayTime' => 12, 'executionTime' => 345,
        'output' => [{ 'cost' => 0.01, 'result' => { 'usage' => { 'prompt_tokens' => 10, 'completion_tokens' => 2 } } }]
      }
    }
    metrics = ModelV5.provider_metrics(response)
    assert_equal 10, metrics.dig('usage', 'prompt_tokens')
    assert_equal 0.01, metrics['endpoint_reported_cost']
    assert_equal 345, metrics['execution_time_ms']
  end
end
