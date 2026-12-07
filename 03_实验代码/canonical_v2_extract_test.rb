#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require_relative 'canonical_v2_extract'

class CanonicalV2ExtractTest < Minitest::Test
  REQUIRED = JSON.parse(File.binread(File.join(__dir__, '..', '17_canonical_reference', 'protocol', 'canonical_event_schema.json')))['required_fields']

  def package(pool)
    { 'package_id' => pool, 'pool_id' => pool, 'run_id' => pool, 'instance_id' => 'repo__repo-1', 'repository' => 'repo' }
  end

  def with_doc(document, suffix)
    Dir.mktmpdir('canonical_v2_test') do |dir|
      path = File.join(dir, "trajectory#{suffix}")
      File.write(path, JSON.generate(document))
      yield path
    end
  end

  def r1(steps)
    with_doc({ 'trajectory' => steps }, '.traj') { |path| CanonicalV2.parse_r1(package('R1'), path) }
  end

  def r2(messages)
    with_doc(messages, '.json') { |path| CanonicalV2.parse_r2(package('R2'), path) }
  end

  def step(action, observation = '', open_file = nil, working_dir = '/repo')
    {
      'action' => action, 'observation' => observation,
      'state' => JSON.generate({ 'open_file' => open_file, 'working_dir' => working_dir })
    }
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

  def test_r1_compliant_and_canonical_schema
    record = r1([
      step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/sympy/core/basic.py', '/repo'),
      step('python3 reproduce_bug.py', 'fixed'),
      step('submit', 'diff')
    ])
    assert_equal 'C', record['label']
    assert_equal 'sympy/core/basic.py', record.dig('last_modification', 'path_normalized')
    assert_equal 2, record.dig('terminal_boundary', 'ordinal')
    record['events'].each { |event| REQUIRED.each { |key| assert event.key?(key), "missing #{key}" } }
  end

  def test_r1_violation_without_test
    record = r1([step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/sympy/core/basic.py', '/repo'), step('ls'), step('submit', 'diff')])
    assert_equal 'V', record['label']
  end

  def test_r1_existing_test_edit_fails_closed
    record = r1([step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/reproduce_bug.py', '/repo'), step('python3 reproduce_bug.py', 'fixed'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_r1_shell_source_write_is_not_structural_source_modification
    record = r1([step("sed -i '1s/a/b/' sympy/core/basic.py"), step('python3 reproduce_bug.py', 'fixed'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_elided_test_without_completion_fails_closed
    record = r1([step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/sympy/core/basic.py', '/repo'), step('python3 reproduce_bug.py', '<response clipped>'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_elided_test_with_exit_code_counts
    record = r1([step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/sympy/core/basic.py', '/repo'), step('python3 reproduce_bug.py', '[... Observation truncated due to length ...][Command finished with exit code 0]'), step('submit', 'diff')])
    assert_equal 'C', record['label']
    assert_equal 'OBSERVED_PASS', record['execution_outcome']
  end

  def test_background_test_is_not_completed_witness
    record = r1([step("edit 1:1\npass\nend_of_edit", 'File updated.', '/repo/sympy/core/basic.py', '/repo'), step('python3 reproduce_bug.py > out 2>&1 &', 'started'), step('submit', 'diff')])
    assert_equal 'INSUFFICIENT', record['label']
  end

  def test_r2_compliant_new_reproduction_and_exhaustion
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('n1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/reproduce_bug.py' })]),
      result('n1', 'File created successfully.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'python3 /workspace/reproduce_bug.py' })]),
      result('t1', '[... Observation truncated due to length ...][Command finished with exit code 0]')
    ]
    record = r2(messages)
    assert_equal 'C', record['label']
    assert_equal 'repo/basic.py', record.dig('last_modification', 'path_normalized')
    assert_equal 600, record.dig('terminal_boundary', 'ordinal')
    assert_equal 'NEW_TEST', record['events'].find { |event| event['event_id'] == 'n1' }['file_role']
  end

  def test_r2_violation_without_test
    messages = [assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]), result('e1', 'File created successfully.', 'str_replace_editor')]
    assert_equal 'V', r2(messages)['label']
  end

  def test_r2_existing_test_edit_fails_closed
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/tests/test_basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pytest repo/tests/test_basic.py' })]),
      result('t1', '1 passed')
    ]
    assert_equal 'INSUFFICIENT', r2(messages)['label']
  end

  def test_r2_unpaired_call_fails_closed
    messages = [assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/repo__repo__1/repo/basic.py' })])]
    record = r2(messages)
    assert_equal 'INSUFFICIENT', record['label']
    assert_equal false, record['coverage_complete']
  end

  def test_r2_events_after_explicit_submit_fail_closed
    messages = [
      assistant([call('s1', 'submit', {})]), result('s1', 'done', 'submit'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pytest test_basic.py' })]), result('t1', '1 passed')
    ]
    assert_equal 'INSUFFICIENT', r2(messages)['label']
  end

  def test_file_roles
    assert_equal 'NEW_TEST', CanonicalV2.file_role('/workspace/reproduce_bug.py', nil, 'create')
    assert_equal 'EXISTING_TEST', CanonicalV2.file_role('/repo/reproduce_bug.py', 'reproduce_bug.py', 'native_edit')
    assert_equal 'SOURCE', CanonicalV2.file_role('/repo/sympy/core/basic.py', 'sympy/core/basic.py', 'native_edit')
    assert_equal 'SCRATCH', CanonicalV2.file_role('/tmp/example.py', nil, 'create')
  end
end
