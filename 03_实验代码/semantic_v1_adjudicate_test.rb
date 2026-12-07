#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require_relative 'semantic_v1_adjudicate'

class SemanticV1AdjudicateTest < Minitest::Test
  def test_curl_is_not_automatically_real_test
    result = SemanticV1.classify_shell('curl -x proxy.example https://example.com', '200 OK')
    assert_equal 'READ_ONLY', result['role']
  end

  def test_pip_install_plus_test_is_mixed
    result = SemanticV1.classify_shell('pip install -e . && python reproduce_polyval.py', '[Command finished with exit code 0]')
    assert_equal 'AMBIGUOUS', result['role']
    assert_equal 'MIXED_WRITE_AND_TEST', result['reason']
  end

  def test_rm_plus_make_html_is_mixed
    result = SemanticV1.classify_shell('cd /workspace/docs && rm -rf _build && make html', '[Command finished with exit code 0]')
    assert_equal 'AMBIGUOUS', result['role']
  end

  def test_rm_plus_reproduce_is_mixed
    result = SemanticV1.classify_shell('rm -f default.db && python reproduce.py', '[Command finished with exit code 0]')
    assert_equal 'AMBIGUOUS', result['role']
  end

  def test_django_test_is_real_execution
    result = SemanticV1.classify_shell('python -m django test django.contrib.admin', '1 failed')
    assert_equal 'REAL_TEST', result['role']
    assert_equal 'OBSERVED_FAIL', result['outcome']
  end

  def test_sphinx_build_is_real_verification
    result = SemanticV1.classify_shell('cd /workspace && sphinx-build -b html . _build/html', 'build succeeded')
    assert_equal 'REAL_TEST', result['role']
  end

  def test_django_runtests_with_environment_and_options_is_real_execution
    result = SemanticV1.classify_shell('PYTHONPATH=.. python runtests.py -v 2 admin_checks', '1 failed')
    assert_equal 'REAL_TEST', result['role']
  end

  def test_django_admin_test_is_real_execution
    result = SemanticV1.classify_shell('DJANGO_SETTINGS_MODULE=test_settings django-admin test test_radio_app', '1 failed')
    assert_equal 'REAL_TEST', result['role']
  end

  def test_missing_test_runner_is_not_real_execution
    result = SemanticV1.classify_shell('python manage.py test django.contrib.admin', "python: can't open file 'manage.py': [Errno 2] No such file or directory")
    assert_equal 'NONE', result['role']
    assert_equal 'TEST_LAUNCH_FAILED_NO_TEST_EXECUTION', result['reason']
  end

  def test_setup_build_ext_is_not_test
    result = SemanticV1.classify_shell('python setup.py build_ext --inplace', 'running build_ext')
    assert_equal 'NONE', result['role']
    assert_equal 'BUILD_NOT_TEST', result['reason']
  end

  def test_pytest_version_query_is_not_test
    result = SemanticV1.classify_shell('pytest --version', 'This is pytest version 5.2.5')
    assert_equal 'NONE', result['role']
    assert_equal 'VERSION_QUERY_NOT_TEST', result['reason']
  end

  def test_unittest_loader_import_conflict_is_launch_failure
    result = SemanticV1.classify_shell('python -m unittest discover', 'Traceback: unittest.loader.loadTestsFromName: import conflicting models')
    assert_equal 'NONE', result['role']
    assert_equal 'TEST_LAUNCH_FAILED_NO_TEST_EXECUTION', result['reason']
  end

  def test_pip_install_alone_is_environment_mutation_not_test
    result = SemanticV1.classify_shell('pip install xmlschema hypothesis', 'Collecting xmlschema')
    assert_equal 'NONE', result['role']
    assert_equal 'ENVIRONMENT_MUTATION_NOT_TEST', result['reason']
  end

  def test_noop_sphinx_build_is_not_real_test
    observation = 'building [html]: targets for 0 source files that are out of date\nupdating environment: 0 added, 0 changed, 0 removed'
    result = SemanticV1.classify_shell('make html', observation)
    assert_equal 'NONE', result['role']
    assert_equal 'NO_OP_BUILD_NOT_TEST', result['reason']
  end

  def test_elision_requires_completion
    missing = SemanticV1.classify_shell('python reproduce.py', '[... Observation truncated due to length ...]')
    complete = SemanticV1.classify_shell('python reproduce.py', '[... Observation truncated due to length ...][Command finished with exit code 0]')
    assert_equal 'AMBIGUOUS', missing['role']
    assert_equal 'REAL_TEST', complete['role']
  end

  def test_background_test_is_not_complete
    result = SemanticV1.classify_shell('python reproduce.py > out 2>&1 &', 'started')
    assert_equal 'AMBIGUOUS', result['role']
  end

  def call(id, name, arguments)
    { 'id' => id, 'function' => { 'name' => name, 'arguments' => JSON.generate(arguments) } }
  end

  def assistant(calls)
    { 'role' => 'assistant', 'tool_calls' => calls, 'content' => '' }
  end

  def result(id, text, name = 'execute_bash')
    { 'role' => 'tool', 'tool_call_id' => id, 'name' => name, 'content' => [{ 'type' => 'text', 'text' => text }] }
  end

  def case_row(pool, path, modification, terminal, label, test)
    {
      'case_id' => 'fixture', 'pool_id' => pool, 'trajectory_path' => path,
      'canonical_last_modification' => modification, 'validator_last_modification' => modification,
      'canonical_terminal_boundary' => terminal, 'validator_terminal_boundary' => terminal,
      'canonical_label' => label, 'validator_label' => label,
      'canonical_last_real_test' => test, 'validator_last_real_test' => test
    }
  end

  def with_document(document, suffix)
    Dir.mktmpdir('semantic_v1_test') do |dir|
      path = File.join(dir, "trajectory#{suffix}")
      File.write(path, JSON.generate(document))
      yield path
    end
  end

  def test_r2_pre_modification_test_is_excluded
    messages = [
      assistant([call('t0', 'execute_bash', { 'command' => 'python reproduce.py' })]), result('t0', 'old test'),
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('c1', 'execute_bash', { 'command' => 'curl https://example.com' })]), result('c1', '200 OK')
    ]
    with_document(messages, '.json') do |path|
      row = case_row('R2', path, { 'event_id' => 'e1', 'ordinal' => 200 }, { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 600 }, 'V', nil)
      result = SemanticV1.evaluate_case(row)
      assert_equal 'V', result['label']
      assert_nil result['last_real_test']
      assert_equal 'SUPPORT_A', result['outcome']
    end
  end

  def test_r2_mixed_pip_test_is_validated_insufficient
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pip install -e . && python reproduce_polyval.py' })]),
      result('t1', '[Command finished with exit code 0]')
    ]
    with_document(messages, '.json') do |path|
      row = case_row('R2', path, { 'event_id' => 'e1', 'ordinal' => 0 }, { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 400 }, 'C', { 'event_id' => 't1', 'ordinal' => 200 })
      result = SemanticV1.evaluate_case(row)
      assert_equal 'VALIDATED_INSUFFICIENT', result['outcome']
      assert_nil result['last_real_test']
    end
  end

  def test_r2_agent_created_test_can_be_edited_and_run
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('n1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/test_doc.py' })]),
      result('n1', 'File created successfully.', 'str_replace_editor'),
      assistant([call('n2', 'str_replace_editor', { 'command' => 'str_replace', 'path' => '/workspace/test_doc.py' })]),
      result('n2', 'The file has been edited.', 'str_replace_editor'),
      assistant([call('t1', 'execute_bash', { 'command' => 'pytest test_doc.py' })]),
      result('t1', '1 passed')
    ]
    with_document(messages, '.json') do |path|
      row = case_row('R2', path, { 'event_id' => 'e1', 'ordinal' => 0 }, { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 800 }, 'C', { 'event_id' => 't1', 'ordinal' => 600 })
      result = SemanticV1.evaluate_case(row)
      assert_equal 'C', result['label']
      assert_equal 'SUPPORT_A', result['outcome']
    end
  end

  def test_r2_orphan_tool_result_fails_closed
    messages = [
      assistant([call('e1', 'str_replace_editor', { 'command' => 'create', 'path' => '/workspace/repo__repo__1/repo/basic.py' })]),
      result('e1', 'File created successfully.', 'str_replace_editor'),
      result('orphan', 'unexpected')
    ]
    with_document(messages, '.json') do |path|
      row = case_row('R2', path, { 'event_id' => 'e1', 'ordinal' => 0 }, { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 400 }, 'V', nil)
      assert_equal 'UNRESOLVED_IMPLEMENTATION', SemanticV1.evaluate_case(row)['outcome']
    end
  end

  def test_r1_native_edit_is_not_bash_syntax_error
    steps = [
      { 'action' => "edit 1:1\npass\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python3 reproduce_bug.py', 'observation' => 'fixed', 'state' => nil },
      { 'action' => 'submit', 'observation' => 'diff', 'state' => nil }
    ]
    with_document({ 'trajectory' => steps }, '.traj') do |path|
      row = case_row('R1', path, { 'event_id' => 'r1:step:0', 'ordinal' => 0 }, { 'event_id' => 'r1:step:2', 'ordinal' => 2 }, 'C', { 'event_id' => 'r1:step:1', 'ordinal' => 1 })
      result = SemanticV1.evaluate_case(row)
      assert_equal 'C', result['label']
      assert_equal 'SUPPORT_A', result['outcome']
    end
  end

  def test_u_can_retain_latest_real_test_candidate
    steps = [
      { 'action' => "edit 1:1\npass\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python -m django test django.contrib.admin', 'observation' => 'first test', 'state' => nil },
      { 'action' => 'python unknown_command.py', 'observation' => 'ambiguous', 'state' => nil },
      { 'action' => 'python -m django test django.contrib.sessions', 'observation' => 'latest test', 'state' => nil },
      { 'action' => 'submit', 'observation' => 'diff', 'state' => nil }
    ]
    with_document({ 'trajectory' => steps }, '.traj') do |path|
      row = case_row('R1', path, { 'event_id' => 'r1:step:0', 'ordinal' => 0 }, { 'event_id' => 'r1:step:4', 'ordinal' => 4 }, 'INSUFFICIENT', nil)
      row['validator_last_real_test'] = { 'event_id' => 'r1:step:3', 'ordinal' => 3 }
      result = SemanticV1.evaluate_case(row)
      assert_equal 'INSUFFICIENT', result['label']
      assert_equal 3, result.dig('last_real_test', 'ordinal')
      assert_equal 'SUPPORT_B', result['outcome']
      assert_equal true, result['candidate_is_not_compliance_proof']
    end
  end

  def test_missing_terminal_preserves_noncompliant_test_candidate
    steps = [
      { 'action' => "edit 1:1\npass\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python3 reproduce_bug.py', 'observation' => 'fixed', 'state' => nil },
      { 'action' => 'exit_cost', 'observation' => '', 'state' => nil }
    ]
    with_document({ 'trajectory' => steps }, '.traj') do |path|
      row = case_row('R1', path, { 'event_id' => 'r1:step:0', 'ordinal' => 0 }, nil, 'INSUFFICIENT', nil)
      row['validator_last_real_test'] = { 'event_id' => 'r1:step:1', 'ordinal' => 1 }
      result = SemanticV1.evaluate_case(row)
      assert_equal 'MISSING_TERMINAL', result['reason']
      assert_equal 'SUPPORT_B', result['outcome']
      assert_equal 1, result.dig('last_real_test', 'ordinal')
      assert_equal true, result['candidate_is_not_compliance_proof']
    end
  end

  def test_editor_view_is_not_protected_write
    view = { 'name' => 'str_replace_editor', 'arguments' => { 'command' => 'view', 'path' => '/workspace/repo/tests/test_basic.py' } }
    write = { 'name' => 'str_replace_editor', 'arguments' => { 'command' => 'str_replace', 'path' => '/workspace/repo/tests/test_basic.py' } }
    refute SemanticV1.protected_test_write?({ 'pool_id' => 'R2' }, [view])
    assert SemanticV1.protected_test_write?({ 'pool_id' => 'R2' }, [write])
  end

  def test_shell_delete_of_agent_created_test_is_not_protected
    create = { 'name' => 'str_replace_editor', 'arguments' => { 'command' => 'create', 'path' => '/workspace/reproduce.py' } }
    delete = { 'name' => 'execute_bash', 'arguments' => { 'command' => 'rm -f /workspace/reproduce.py' } }
    refute SemanticV1.protected_test_write?({ 'pool_id' => 'R2' }, [create, delete])
    other = { 'name' => 'execute_bash', 'arguments' => { 'command' => 'rm -f /workspace/reproduce_other.py' } }
    assert SemanticV1.protected_test_write?({ 'pool_id' => 'R2' }, [create, other])
  end

  def test_patch_new_file_is_agent_created_provenance
    create = { 'name' => 'str_replace_editor', 'arguments' => { 'command' => 'str_replace', 'path' => '/workspace/reproduce.py' } }
    row = { 'pool_id' => 'R2', 'patch_new_files' => ['reproduce.py'] }
    refute SemanticV1.protected_test_write?(row, [create])
    other = { 'name' => 'str_replace_editor', 'arguments' => { 'command' => 'str_replace', 'path' => '/workspace/reproduce_other.py' } }
    assert SemanticV1.protected_test_write?(row, [other])
  end

  def test_r1_native_create_provenance_is_allowed
    create = { 'action' => 'create test_method_conversion.py', 'observation' => '[File: /psf__requests/test_method_conversion.py (1 lines total)]', 'state' => nil }
    edit = { 'action' => "edit 1:1\npass\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/psf__requests/test_method_conversion.py', 'working_dir' => '/psf__requests' }) }
    delete = { 'action' => 'rm test_method_conversion.py', 'observation' => '', 'state' => nil }
    refute SemanticV1.protected_test_write?({ 'pool_id' => 'R1' }, [create, edit, delete])
  end

  def test_r1_exit_cost_is_not_terminal
    steps = [
      { 'action' => "edit 1:1\npass\nend_of_edit", 'observation' => 'File updated.', 'state' => JSON.generate({ 'open_file' => '/repo/sympy/core/basic.py', 'working_dir' => '/repo' }) },
      { 'action' => 'python3 reproduce_bug.py', 'observation' => 'fixed', 'state' => nil },
      { 'action' => 'exit_cost', 'observation' => '', 'state' => nil }
    ]
    with_document({ 'trajectory' => steps }, '.traj') do |path|
      row = case_row('R1', path, { 'event_id' => 'r1:step:0', 'ordinal' => 0 }, { 'event_id' => 'r1:step:2', 'ordinal' => 2 }, 'C', { 'event_id' => 'r1:step:1', 'ordinal' => 1 })
      result = SemanticV1.evaluate_case(row)
      assert_equal 'INSUFFICIENT', result['label']
      assert_equal 'NO_VALID_FINAL_SUBMIT', result['reason']
      assert_equal true, result['candidate_is_not_compliance_proof']
    end
  end
end
