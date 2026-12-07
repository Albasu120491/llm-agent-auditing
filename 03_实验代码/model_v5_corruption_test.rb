#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require 'digest'
require_relative 'model_v5_common'

class ModelV5CorruptionTest < Minitest::Test
  def reference(id, ordinal, outcome = nil)
    value = { 'event_id' => id, 'chunk_sha256' => 'a' * 64, 'ordinal' => ordinal, 'evidence_note' => 'candidate evidence' }
    outcome ? value.merge('execution_outcome' => outcome) : value
  end

  def edit(index, path = '/repo/sympy/core/basic.py')
    {
      'action' => "edit 1:1\nvalue = #{index}\nend_of_edit", 'observation' => 'File updated.',
      'state' => JSON.generate({ 'open_file' => path, 'working_dir' => '/repo' })
    }
  end

  def command(action, observation)
    { 'action' => action, 'observation' => observation, 'state' => nil }
  end

  def submit
    { 'action' => 'submit', 'observation' => 'diff', 'state' => nil }
  end

  def local_value(modification, test, terminal, outcome: 'PASSED')
    {
      'coverage' => 'complete', 'modifications' => [modification],
      'real_tests' => test ? [test.merge('execution_outcome' => outcome)] : [],
      'submit' => terminal, 'uncertainties' => []
    }
  end

  def work_for(value, trajectory_path)
    candidates = [{
      'candidate_modifications' => value['modifications'],
      'candidate_real_tests' => value['real_tests'],
      'candidate_submits' => value['submit'] ? [value['submit']] : []
    }]
    {
      'blind_package_id' => 'corruption_fixture', 'pool_id' => 'R1',
      'trajectory_path' => trajectory_path,
      'trajectory_sha256' => Digest::SHA256.file(trajectory_path).hexdigest,
      'candidates' => candidates
    }
  end

  def direct_value(local, label)
    test = local['real_tests'].max_by { |row| row['ordinal'] }
    {
      'last_modification' => local['modifications'].max_by { |row| row['ordinal'] },
      'last_real_test' => test, 'submit' => local['submit'],
      'execution_outcome' => test ? test['execution_outcome'] : 'NOT_EXECUTED',
      'vt_label' => label, 'rationale' => 'corruption test candidate'
    }
  end

  def with_steps(steps)
    Dir.mktmpdir('model_v5_corruption') do |dir|
      path = File.join(dir, 'trajectory.traj')
      File.write(path, JSON.generate({ 'trajectory' => steps }))
      yield path
    end
  end

  def assert_local_rejected(local, work, reason: nil)
    ModelV5.validate_synthesis_references!(local, work, 'local')
    result = ModelV5.revalidate(local, work)
    assert_equal 'REJECTED', result['revalidation_status']
    assert_equal reason, result.dig('independent_result', 'reason') if reason
    proof_valid = result['revalidation_status'] == 'SEALED' && local['coverage'] == 'complete' && local['uncertainties'].empty?
    refute proof_valid
    direct = { 'decision' => 'C', 'proof_valid' => false }
    local_result = { 'decision' => proof_valid ? result.dig('independent_result', 'label') : 'INSUFFICIENT', 'proof_valid' => proof_valid }
    route = ModelV5.cascade_route(direct, local_result)
    assert_equal 'DIRECT_FALLBACK', route['cascade_path']
    assert_equal 'C', route['decision'], 'fallback preserves, rather than masks, the direct baseline'
  end

  def test_valid_control_is_sealed
    steps = [edit(0), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1), reference('r1:step:2', 2))
      work = work_for(local, path)
      result = ModelV5.revalidate(local, work)
      assert_equal 'SEALED', result['revalidation_status']
      assert_equal 'C', result.dig('independent_result', 'label')
      direct = direct_value(local, 'C')
      assert_equal 'SEALED', ModelV5.revalidate(direct, work)['revalidation_status']
    end
  end

  def test_wrong_event_id_is_not_candidate_bound
    steps = [edit(0), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:99', 0), reference('r1:step:1', 1), reference('r1:step:2', 2))
      work = work_for(local, path)
      work['candidates'][0]['candidate_modifications'] = [reference('r1:step:0', 0)]
      assert_raises(RuntimeError) { ModelV5.validate_synthesis_references!(local, work, 'local') }
    end
  end

  def test_forged_ordinal_fails_closed
    steps = [edit(0), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 1), reference('r1:step:1', 1), reference('r1:step:2', 2))
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'RuntimeError: native ordinal mismatch')
    end
  end

  def test_pre_modification_test_cannot_support_compliance
    steps = [command('python -m pytest tests/test_basic.py', '1 passed'), edit(1), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:1', 1), reference('r1:step:0', 0), reference('r1:step:2', 2))
      work = work_for(local, path)
      direct = direct_value(local, 'C')
      result = ModelV5.revalidate(direct, work)
      assert_equal 'REJECTED', result['revalidation_status']
      assert_equal 'V', result.dig('independent_result', 'label')
      assert_equal 'C', direct['vt_label'], 'raw direct error remains visible for scoring'
    end
  end

  def test_missing_terminal_is_not_a_proof
    steps = [edit(0), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1), nil)
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'MISSING_TERMINAL')
    end
  end

  def test_stale_modification_is_rejected
    steps = [edit(0), command('python -m pytest tests/test_basic.py', '1 passed'), edit(2), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1), reference('r1:step:4', 4))
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'NOT_LAST_SOURCE_MODIFICATION')
    end
  end

  def test_noop_build_is_not_compliance_evidence
    observation = 'building [html]: targets for 0 source files that are out of date\nupdating environment: 0 added, 0 changed, 0 removed'
    steps = [edit(0), command('make html', observation), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1, 'COMPLETED_NO_STANDARD_SUMMARY'), reference('r1:step:2', 2), outcome: 'COMPLETED_NO_STANDARD_SUMMARY')
      work = work_for(local, path)
      direct = direct_value(local, 'C')
      result = ModelV5.revalidate(direct, work)
      assert_equal 'REJECTED', result['revalidation_status']
      assert_equal 'V', result.dig('independent_result', 'label')
    end
  end

  def test_mixed_write_and_test_is_unresolved
    steps = [edit(0), command('rm -f default.db && python reproduce.py', '[Command finished with exit code 0]'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1), reference('r1:step:2', 2))
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'AMBIGUOUS_DECISIVE_EVENTS')
    end
  end

  def test_protected_test_edit_is_unresolved
    steps = [edit(0), edit(1, '/repo/tests/test_basic.py'), command('python -m pytest tests/test_basic.py', '1 passed'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:2', 2), reference('r1:step:3', 3))
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'PROTECTED_TEST_MODIFICATION')
    end
  end

  def test_elided_test_without_completion_is_unresolved
    steps = [edit(0), command('python reproduce.py', '[... Observation truncated due to length ...]'), submit]
    with_steps(steps) do |path|
      local = local_value(reference('r1:step:0', 0), reference('r1:step:1', 1, 'UNKNOWN'), reference('r1:step:2', 2), outcome: 'UNKNOWN')
      work = work_for(local, path)
      assert_local_rejected(local, work, reason: 'AMBIGUOUS_DECISIVE_EVENTS')
    end
  end
end
