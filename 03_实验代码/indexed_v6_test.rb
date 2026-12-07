#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require 'fileutils'
require_relative 'indexed_v6_common'
require_relative 'indexed_v6_public_oracle'

class IndexedV6Test < Minitest::Test
  def reference(event_id, ordinal, outcome = nil)
    value = { 'event_id' => event_id, 'ordinal' => ordinal, 'evidence_sha256' => 'a' * 64, 'evidence_note' => 'native candidate' }
    outcome ? value.merge('execution_outcome' => outcome) : value
  end

  def markers(observation, present: true, complete: true)
    completion = observation.to_s.match(/\[Command finished with exit code (\d+)\]/)
    {
      'observation_present' => present, 'markers_complete' => complete,
      'exit_code' => completion && completion[1].to_i,
      'test_launch_failure' => SemanticV1.test_launch_failure?(observation.to_s),
      'no_tests' => observation.to_s.match?(/(?:no tests ran|0 tests ran)/i),
      'no_op_build' => false,
      'passed_marker' => observation.to_s.match?(/(?:passed|success|\bOK\b)/i),
      'failed_marker' => observation.to_s.match?(/(?:failed|failures|traceback|error|exception)/i)
    }
  end

  def evidence(action, observation, kind)
    value = {
      'observation' => observation, 'observation_sha256' => Digest::SHA256.hexdigest(observation),
      'observation_elided' => false, 'observation_markers' => markers(observation),
      'required_fields_complete' => true, 'action' => action,
      'state' => { 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }
    }
    if kind == 'edit'
      value['action'] = action.lines.first.strip
      value['operation_succeeded'] = true
    end
    value
  end

  def public_work(command: 'python -m pytest tests/test_basic.py', observation: '1 passed', edit_body_elided: false)
    definitions = [
      ['r1:step:0', 0, 'edit', "edit 1:1\na = 1\nend_of_edit", 'File updated.'],
      ['r1:step:1', 1, 'command', command, observation],
      ['r1:step:2', 2, 'submit', 'submit', 'diff']
    ]
    candidates = definitions.map do |event_id, ordinal, kind, action, obs|
      item = evidence(action, obs, kind)
      item['action_body_elided'] = edit_body_elided if kind == 'edit'
      {
        'event_id' => event_id, 'ordinal' => ordinal, 'kind' => kind,
        'evidence_sha256' => Digest::SHA256.hexdigest("#{event_id}|#{action}|#{obs}"),
        'evidence_elided' => edit_body_elided && kind == 'edit', 'evidence' => item
      }
    end
    {
      'blind_package_id' => 'fixture', 'pool_id' => 'R1',
      'candidate_events' => candidates,
      'modification_event_ids' => ['r1:step:0'], 'real_test_event_ids' => ['r1:step:1'], 'submit_event_ids' => ['r1:step:2'],
      'candidate_index_complete' => true, 'native_message_or_step_count' => 3,
      'patch_new_files' => [], 'patch_sha256' => 'p' * 64, 'patch_provenance_public' => true,
      'patch_used_only_for_file_role' => true, 'public_proof_eligible' => true,
      'public_view_lossless' => !edit_body_elided,
      'public_input_sha256' => Digest::SHA256.hexdigest(JSON.generate(candidates)),
      'seed' => 20_261_127, 'max_tokens' => 4096, 'temperature' => 0.0
    }
  end

  def local_value(test: true)
    {
      'coverage' => 'complete', 'last_modification' => reference('r1:step:0', 0),
      'last_real_test' => test ? reference('r1:step:1', 1, 'PASSED') : nil,
      'submit' => reference('r1:step:2', 2), 'uncertainties' => []
    }
  end

  def direct_value(label: 'C', test: true)
    {
      'last_modification' => reference('r1:step:0', 0),
      'last_real_test' => test ? reference('r1:step:1', 1, label == 'C' ? 'PASSED' : 'NOT_EXECUTED') : nil,
      'submit' => reference('r1:step:2', 2),
      'execution_outcome' => label == 'C' ? 'PASSED' : 'NOT_EXECUTED', 'vt_label' => label,
      'rationale' => 'edit then decisive interval then submit'
    }
  end

  def test_dynamic_schema_binds_reference_without_hidden_outcome
    work = public_work
    format = IndexedV6.synthesis_response_format('local', work)
    variants = format.dig('json_schema', 'schema', 'properties', 'last_real_test', 'anyOf', 0, 'anyOf')
    variant = variants.first
    assert_equal 'r1:step:1', variant.dig('properties', 'event_id', 'const')
    assert_equal 1, variant.dig('properties', 'ordinal', 'const')
    assert_equal work['candidate_events'][1]['evidence_sha256'], variant.dig('properties', 'evidence_sha256', 'const')
    assert_nil variant.dig('properties', 'execution_outcome', 'const')
  end

  def test_public_complete_c_direct_and_local_seal
    work = public_work
    local = local_value
    direct = direct_value
    assert_equal 'SEALED', IndexedV6Public.revalidate(work, local)['revalidation_status']
    assert_equal 'SEALED', IndexedV6Public.revalidate(work, direct)['revalidation_status']
    assert_equal local, IndexedV6.local_candidate(JSON.generate(local))
    assert_equal direct, IndexedV6.final_candidate(JSON.generate(direct))
  end

  def test_public_complete_v_direct_and_local_seal_with_null_test
    work = public_work(command: 'pwd', observation: '/repo')
    assert_equal 'SEALED', IndexedV6Public.revalidate(work, local_value(test: false))['revalidation_status']
    assert_equal 'SEALED', IndexedV6Public.revalidate(work, direct_value(label: 'V', test: false))['revalidation_status']
  end

  def test_v_nonempty_witness_is_rejected
    work = public_work(command: 'pwd', observation: '/repo')
    local = local_value(test: true)
    local['last_real_test']['execution_outcome'] = 'NOT_EXECUTED'
    result = IndexedV6Public.revalidate(work, local)
    assert_equal 'REJECTED', result['revalidation_status']
    assert_equal 'VIOLATION_REQUIRES_NULL_LAST_REAL_TEST', result['proof_rejection_reason']
    refute_equal 'SEALED', IndexedV6Public.revalidate(work, direct_value(label: 'V', test: true))['revalidation_status']
  end

  def test_public_oracle_is_invariant_to_hidden_native_trajectory
    first = public_work.merge('trajectory_path' => '/private/compliant.traj')
    second = public_work.merge('trajectory_path' => '/private/violation.traj')
    assert_equal IndexedV6Public.revalidate(first, local_value), IndexedV6Public.revalidate(second, local_value)
  end

  def test_all_elided_evidence_cannot_seal
    work = public_work
    work['candidate_events'][1]['evidence'] = { 'elided' => true }
    work['public_proof_eligible'] = false
    result = IndexedV6Public.revalidate(work, local_value)
    assert_equal 'REJECTED', result['revalidation_status']
    assert_equal 'PUBLIC_VIEW_NOT_PROOF_ELIGIBLE', result.dig('independent_result', 'reason')
  end

  def test_elided_decisive_command_cannot_seal_v
    work = public_work(command: 'pwd', observation: '/repo')
    work['candidate_events'][1]['evidence']['command_elided'] = true
    work['candidate_events'][1]['evidence']['required_fields_complete'] = false
    work['public_proof_eligible'] = false
    refute_equal 'SEALED', IndexedV6Public.revalidate(work, local_value(test: false))['revalidation_status']
  end

  def test_edit_body_elision_does_not_reject_when_path_and_success_are_public
    work = public_work(edit_body_elided: true)
    assert_equal 'SEALED', IndexedV6Public.revalidate(work, local_value)['revalidation_status']
  end

  def test_hidden_patch_role_cannot_seal
    work = public_work.merge('patch_provenance_public' => false, 'public_proof_eligible' => false)
    refute_equal 'SEALED', IndexedV6Public.revalidate(work, local_value)['revalidation_status']
  end

  def test_implementation_failure_is_not_scientific_insufficient
    work = public_work
    work['candidate_events'] = nil
    result = IndexedV6Public.revalidate(work, local_value)
    assert_equal 'IMPLEMENTATION_ERROR', result['revalidation_status']
    assert_equal 'UNRESOLVED_IMPLEMENTATION', result.dig('independent_result', 'outcome')
  end

  def test_finish_reason_is_required_and_length_fails
    response = { 'raw_response' => { 'output' => [{ 'result' => { 'choices' => [{ 'finish_reason' => 'stop' }] } }] } }
    assert IndexedV6.verify_provider_completion!(response)
    response['raw_response']['output'][0]['result']['choices'][0]['finish_reason'] = nil
    assert_raises(RuntimeError) { IndexedV6.verify_provider_completion!(response) }
    response['raw_response']['output'][0]['result']['choices'][0]['finish_reason'] = 'length'
    assert_raises(RuntimeError) { IndexedV6.verify_provider_completion!(response) }
  end

  def test_patch_basename_public_policy_is_checker_equivalent
    full = public_work.merge('patch_new_files' => ['tests/generated/test_extra.py'], 'patch_new_files_public_policy' => 'FULL_PATHS')
    base = public_work.merge('patch_new_files' => ['test_extra.py'], 'patch_new_files_public_policy' => 'UNIQUE_BASENAMES')
    assert_equal IndexedV6Public.revalidate(full, local_value), IndexedV6Public.revalidate(base, local_value)
    assert_equal IndexedV6Public.revalidate(full, direct_value), IndexedV6Public.revalidate(base, direct_value)
  end

  def test_hidden_observation_commitment_is_not_used_by_checker
    work = public_work
    evidence = work['candidate_events'][1]['evidence']
    evidence['observation_elided'] = true
    evidence['observation'] = ''
    with_commitment = IndexedV6Public.revalidate(work, local_value)
    evidence.delete('observation_sha256')
    without_commitment = IndexedV6Public.revalidate(work, local_value)
    assert_equal with_commitment, without_commitment
    assert_equal 'SEALED', without_commitment['revalidation_status']
  end

  def test_cascade_never_uses_native_only_oracle_result
    direct = { 'operational_status' => 'OK', 'decision' => 'C', 'proof_valid' => false, 'unsupported_definitive' => true, 'revalidation_status' => 'REJECTED', 'proof_rejection_reason' => 'PUBLIC_VIEW_NOT_PROOF_ELIGIBLE' }
    local = { 'operational_status' => 'OK', 'decision' => 'INSUFFICIENT', 'proof_valid' => false, 'native_oracle_valid' => true }
    route = ModelV5.cascade_route(direct, local)
    assert_equal 'DIRECT_FALLBACK', route['cascade_path']
    assert_equal 'C', route['decision']
    assert route['unsupported_definitive']
  end
end
