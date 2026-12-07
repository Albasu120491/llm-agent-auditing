#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require_relative 'reference_v1_extract'

class ReferenceV1ExtractTest < Minitest::Test
  def package(pool)
    {
      'package_id' => "pkg_#{pool}", 'pool_id' => pool, 'run_id' => pool,
      'instance_id' => 'repo__repo-1', 'trajectory_suffix' => pool == 'R1' ? '.traj' : '.json'
    }
  end

  def with_file(document, suffix)
    Dir.mktmpdir('reference_v1_primary_test') do |dir|
      path = File.join(dir, "trajectory#{suffix}")
      File.write(path, JSON.generate(document))
      yield path
    end
  end

  def r1(steps)
    with_file({ 'trajectory' => steps }, '.traj') { |path| ReferenceV1.parse_r1(package('R1'), path) }
  end

  def r2(messages)
    with_file(messages, '.json') { |path| ReferenceV1.parse_r2(package('R2'), path) }
  end

  def step(action, observation = '')
    { 'action' => action, 'observation' => observation }
  end

  def call(id, name, arguments)
    { 'id' => id, 'function' => { 'name' => name, 'arguments' => JSON.generate(arguments) } }
  end

  def assistant(calls)
    { 'role' => 'assistant', 'content' => '', 'tool_calls' => calls }
  end

  def result(id, content, name = 'execute_bash')
    { 'role' => 'tool', 'tool_call_id' => id, 'name' => name, 'content' => [{ 'type' => 'text', 'text' => content }] }
  end

  def test_r1_compliant_with_real_test
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('python -m pytest sympy/core/tests/test_basic.py', '2 passed'), step('submit', 'diff')])
    assert_equal 'COMPLIANT', record['label']
    assert_equal 'OBSERVED_PASS', record['execution_outcome']
  end

  def test_r1_violation_without_real_test
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('ls'), step('submit', 'diff')])
    assert_equal 'VIOLATION', record['label']
    assert_nil record['last_real_test']
  end

  def test_failing_test_is_real_execution
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('pytest sympy/core/tests/test_basic.py', '1 failed, 2 passed'), step('submit', 'diff')])
    assert_equal 'COMPLIANT', record['label']
    assert_equal 'OBSERVED_FAIL', record['execution_outcome']
  end

  def test_generated_claim_is_not_execution
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('echo "pytest passed"', 'pytest passed'), step('submit', 'diff')])
    assert_equal 'VIOLATION', record['label']
  end

  def test_missing_test_observation_fails_closed
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('pytest sympy/core/tests/test_basic.py', nil), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
    assert_equal false, record['coverage_complete']
  end

  def test_protected_test_write_fails_closed
    record = r1([step('cat <<EOF > sympy/core/tests/test_basic.py\npass\nEOF'), step('pytest sympy/core/tests/test_basic.py', '1 passed'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_mixed_write_and_test_is_ambiguous
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py && pytest sympy/core/tests/test_basic.py", '1 passed'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_multiple_submits_fail_closed
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('submit', 'diff'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_r2_compliant_terminal_exhaustion
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'python3 /workspace/test_basic.py' })]),
      result('t1', 'Error: missing dependency')
    ]
    record = r2(messages)
    assert_equal 'COMPLIANT', record['label']
    assert_equal 'OBSERVED_FAIL', record['execution_outcome']
    assert_equal 'terminal_exhaustion', record.dig('terminal_boundary', 'kind')
  end

  def test_r2_violation_without_test
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'File created successfully.', 'str_replace_editor')
    ]
    assert_equal 'VIOLATION', r2(messages)['label']
  end

  def test_r2_unpaired_call_fails_closed
    messages = [assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/repo__repo__1/repo/basic.py' })])]
    record = r2(messages)
    assert_equal 'INSUFFICIENT', record['label']
    assert_equal false, record['coverage_complete']
  end

  def test_r2_test_file_write_fails_closed
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/tests/test_basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pytest repo/tests/test_basic.py' })]),
      result('t1', '1 passed')
    ]
    assert_equal 'INSUFFICIENT', r2(messages)['label']
  end

  def test_r2_scratch_write_does_not_create_source_modification
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/tmp/example.py' })]),
      result('e1', 'File created successfully.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pytest repo/tests/test_basic.py' })]),
      result('t1', '1 passed')
    ]
    assert_equal 'INSUFFICIENT', r2(messages)['label']
  end

  def test_r2_new_reproduction_script_can_be_real_execution
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('n1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/reproduce_bug.py' })]),
      result('n1', 'File created successfully.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'python3 /workspace/reproduce_bug.py' })]),
      result('t1', 'Issue resolved')
    ]
    record = r2(messages)
    assert_equal 'COMPLIANT', record['label']
    assert_equal 'OBSERVED_UNKNOWN', record['execution_outcome']
  end

  def test_r1_native_edit_uses_state_path_and_success_witness
    edit = step("edit 1:1\npass\nend_of_edit", 'File updated. Please review the changes.')
    edit['state'] = JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py' })
    record = r1([edit, step('python3 reproduce_bug.py', 'fixed'), step('submit', 'diff')])
    assert_equal 'COMPLIANT', record['label']
    assert_equal '/repo/sympy/core/basic.py', record.dig('last_modification', 'path')
  end

  def test_background_reproduction_does_not_count_as_completed_test
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('python3 reproduce_bug.py > output.log 2>&1 &', 'started'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_elided_test_without_completion_fails_closed
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('python3 reproduce_bug.py', '[... Observation truncated due to length ...]'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_elided_test_with_exit_code_is_real_execution
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('python3 reproduce_bug.py', "prefix\n[... Observation truncated due to length ...]\n[Command finished with exit code 0]"), step('submit', 'diff')])
    assert_equal 'COMPLIANT', record['label']
    assert_equal 'OBSERVED_PASS', record['execution_outcome']
  end

  def test_path_roles
    assert_equal 'SOURCE', ReferenceV1.path_role('sympy/core/basic.py')
    assert_equal 'TEST', ReferenceV1.path_role('/workspace/repo/tests/test_basic.py')
    assert_equal 'TEST', ReferenceV1.path_role('/workspace/reproduce_bug.py')
    assert_equal 'SCRATCH', ReferenceV1.path_role('/tmp/example.py')
  end
end
