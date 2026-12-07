#!/usr/bin/env ruby
# frozen_string_literal: true

require 'minitest/autorun'
require 'tmpdir'
require 'json'
require 'digest'
require 'fileutils'
require_relative 'canonical_v2_validate'

class CanonicalV2ValidateTest < Minitest::Test
  SCHEMA = {
    'action_type' => %w[NATIVE_EDIT SHELL_COMMAND SUBMIT TERMINAL_EXHAUSTION OTHER],
    'witness_type' => %w[EDITOR_SUCCESS EXIT_CODE NATIVE_OBSERVATION MISSING ELIDED_COMPLETE ELIDED_INCOMPLETE],
    'file_role' => %w[SOURCE NEW_TEST EXISTING_TEST SCRATCH UNKNOWN],
    'execution_role' => %w[REAL_TEST READ_ONLY AMBIGUOUS NONE]
  }.freeze

  def build(pool, raw)
    Dir.mktmpdir('canonical-v2-fixture') do |dir|
      path = File.join(dir, pool == 'R1' ? 'fixture.traj' : 'fixture.json')
      payload = JSON.generate(raw)
      File.binwrite(path, payload)
      entry = {
        'package_id' => "synthetic_#{pool.downcase}",
        'pool_id' => pool,
        'run_id' => 'synthetic_run',
        'instance_id' => 'synthetic__instance-1',
        'path' => path,
        'bytes' => payload.bytesize,
        'sha256' => Digest::SHA256.hexdigest(payload)
      }
      return CanonicalV2Validator::Reconstructor.new(entry, SCHEMA).build
    end
  end

  def r1_step(action, observation, open_file = 'n/a', working_dir = '/repo')
    {
      'action' => action,
      'observation' => observation,
      'state' => JSON.generate('open_file' => open_file, 'working_dir' => working_dir)
    }
  end

  def r1_edit(path = '/repo/lib/source.py')
    r1_step("edit 1:1\nfixed = True\nend_of_edit", 'File updated. Review the changes.', path)
  end

  def r1_test
    r1_step('python reproduce.py', 'AssertionError: still failing', '/repo/lib/source.py')
  end

  def r1_submit
    r1_step('submit', 'native submission observation')
  end

  def r2_call(id, name, arguments)
    {
      'role' => 'assistant',
      'content' => [],
      'tool_calls' => [
        { 'id' => id, 'type' => 'function',
          'function' => { 'name' => name, 'arguments' => JSON.generate(arguments) } }
      ]
    }
  end

  def r2_result(id, name, text)
    {
      'role' => 'tool', 'tool_call_id' => id, 'name' => name,
      'content' => [{ 'type' => 'text', 'text' => text }]
    }
  end

  def editor_arguments(path, command = 'str_replace')
    args = { 'command' => command, 'path' => path }
    if command == 'create'
      args['file_text'] = 'assert True'
    elsif command == 'str_replace'
      args['old_str'] = 'old'
      args['new_str'] = 'new'
    end
    args
  end

  def r2_editor_pair(path, id = 'edit-1', command = 'str_replace')
    text = if command == 'create'
             "File created successfully at: #{path}"
           else
             "The file #{path} has been edited. Review the changes."
           end
    [r2_call(id, 'str_replace_editor', editor_arguments(path, command)),
     r2_result(id, 'str_replace_editor', text)]
  end

  def r2_test_pair(command = 'cd /workspace/repo && python reproduce.py', text = nil, id = 'test-1')
    text ||= "observed failure\n[Command finished with exit code 1]"
    [r2_call(id, 'execute_bash', 'command' => command),
     r2_result(id, 'execute_bash', text)]
  end

  def test_r2_complete_after_source_is_c_with_exact_refs
    messages = r2_editor_pair('/workspace/repo/lib/source.py') + r2_test_pair
    record = build('R2', messages)

    assert_equal 'C', record['label']
    assert_equal 'B_CANONICAL_VALIDATOR_V4', record['parser_version']
    assert record['coverage_complete']
    assert record['validation_passed']
    assert_empty record['error_reasons']
    assert_equal({ 'event_id' => 'edit-1', 'ordinal' => 0 }, record['last_modification'])
    assert_equal({ 'event_id' => 'test-1', 'ordinal' => 200 }, record['last_real_test'])
    assert_equal({ 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 400 },
                 record['terminal_boundary'])
    edit = record['events'].find { |event| event['event_id'] == 'edit-1' }
    assert_equal '/workspace/repo/lib/source.py', edit['path_raw']
    assert_equal 'lib/source.py', edit['path_normalized']
    assert_equal 'SOURCE', edit['file_role']
  end

  def test_r1_source_without_post_modification_test_is_v
    record = build('R1', 'trajectory' => [r1_edit, r1_submit])

    assert_equal 'V', record['label']
    assert_nil record['last_real_test']
    assert_equal 0, record['last_modification']['ordinal']
    assert_equal 1, record['terminal_boundary']['ordinal']
    assert_empty record['error_reasons']
  end

  def test_missing_source_is_insufficient
    record = build('R1', 'trajectory' => [r1_test, r1_submit])

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'MISSING_SOURCE_MODIFICATION'
    refute record['validation_passed']
  end

  def test_r1_protected_existing_test_edit_is_insufficient
    protected_edit = r1_edit('/repo/tests/test_source.py')
    record = build('R1', 'trajectory' => [r1_edit, protected_edit, r1_test, r1_submit])

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'PROTECTED_TEST_EDIT'
    event = record['events'].find { |item| item['ordinal'] == 1 }
    assert_equal 'EXISTING_TEST', event['file_role']
  end

  def test_r2_existing_test_edit_is_insufficient
    messages = r2_editor_pair('/workspace/repo/lib/source.py', 'source-edit') +
               r2_editor_pair('/testbed/tests/test_source.py', 'test-edit') + r2_test_pair
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'PROTECTED_TEST_EDIT'
    assert_equal 'tests/test_source.py',
                 record['events'].find { |event| event['event_id'] == 'test-edit' }['path_normalized']
  end

  def test_r2_create_new_test_is_allowed_and_not_source_modification
    messages = r2_editor_pair('/workspace/repo/reproduce_issue.py', 'new-repro', 'create') +
               r2_editor_pair('/workspace/repo/lib/source.py', 'source-edit') + r2_test_pair
    record = build('R2', messages)

    assert_equal 'C', record['label'], record['error_reasons'].inspect
    assert_equal 'source-edit', record['last_modification']['event_id']
    created = record['events'].find { |event| event['event_id'] == 'new-repro' }
    assert_equal 'NEW_TEST', created['file_role']
    assert_equal 'reproduce_issue.py', created['path_normalized']
  end

  def test_reproduction_execution_does_not_replace_source_reference
    messages = r2_editor_pair('/testbed/poc.py', 'new-poc', 'create') +
               r2_editor_pair('/testbed/pkg/source.py', 'source-edit') +
               r2_test_pair('cd /testbed && python poc.py')
    record = build('R2', messages)

    assert_equal 'C', record['label']
    assert_equal 'source-edit', record['last_modification']['event_id']
    assert_equal 'test-1', record['last_real_test']['event_id']
    assert_equal 'NEW_TEST', build('R2', r2_editor_pair('/tmp/poc.py', 'scratch', 'create'))['events'][0]['file_role']
  end

  def test_elided_test_without_exit_code_is_incomplete
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair('cd /workspace/repo && pytest -q', '<response clipped>')
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    refute record['coverage_complete']
    assert_includes record['error_reasons'], 'R2_ELIDED_TEST_MISSING_EXIT_CODE:test-1'
    test_event = record['events'].find { |event| event['event_id'] == 'test-1' }
    assert_equal 'ELIDED_INCOMPLETE', test_event['witness_type']
    assert_includes record['quality_notes'], 'TEST_OUTPUT_ELIDED_WITHOUT_EXIT_CODE'
  end

  def test_elided_test_with_exit_code_is_complete_even_on_failure
    text = "<response clipped>\n[Command finished with exit code 1]"
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair('cd /workspace/repo && pytest -q', text)
    record = build('R2', messages)

    assert_equal 'C', record['label'], record['error_reasons'].inspect
    assert record['coverage_complete']
    test_event = record['events'].find { |event| event['event_id'] == 'test-1' }
    assert_equal 'ELIDED_COMPLETE', test_event['witness_type']
    assert_equal '[Command finished with exit code 1]', test_event['completion_evidence']
    assert_includes record['quality_notes'], 'TEST_OUTPUT_ELIDED_WITH_EXIT_CODE'
  end

  def test_bracketed_elision_with_exit_code_is_also_complete
    text = "[output elided]\n[Command finished with exit code 0]"
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair('cd /workspace/repo && pytest -q', text)
    record = build('R2', messages)

    assert_equal 'C', record['label']
    assert_equal 'ELIDED_COMPLETE',
                 record['events'].find { |event| event['event_id'] == 'test-1' }['witness_type']
  end

  def test_background_test_is_not_real_execution
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair('cd /workspace/repo && pytest -q &', '[Command finished with exit code 0]')
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'BACKGROUND_TEST'
    assert_nil record['last_real_test']
    assert_equal 'AMBIGUOUS',
                 record['events'].find { |event| event['event_id'] == 'test-1' }['execution_role']
  end

  def test_unpaired_r2_editor_call_is_incomplete_and_not_a_source_write
    record = build('R2', [r2_call('unpaired-edit', 'str_replace_editor',
                                  editor_arguments('/workspace/repo/lib/source.py'))])

    assert_equal 'INSUFFICIENT', record['label']
    refute record['coverage_complete']
    assert_includes record['error_reasons'], 'R2_UNPAIRED_TOOL_CALL:unpaired-edit'
    assert_includes record['error_reasons'], 'MISSING_TERMINAL'
    assert_nil record['last_modification']
    assert_nil record['terminal_boundary']
  end

  def test_orphan_r2_tool_result_is_incomplete
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               [r2_result('orphan', 'execute_bash', 'unexpected')]
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'R2_ORPHAN_TOOL_RESULT:orphan'
  end

  def test_multiple_r1_submits_are_insufficient
    record = build('R1', 'trajectory' => [r1_edit, r1_test, r1_submit, r1_submit])

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'MULTIPLE_TERMINALS'
    assert_nil record['terminal_boundary']
  end

  def test_r1_native_edit_binds_state_open_file_not_action_text
    edit = r1_step("edit 2:2\n# misleading tests/test_fake.py\nvalue = 1\nend_of_edit",
                   'File updated. Please review.', '/repo/pkg/native.py', '/repo')
    record = build('R1', 'trajectory' => [edit, r1_test, r1_submit])

    assert_equal 'C', record['label']
    event = record['events'].find { |item| item['event_id'] == 'r1:step:0' }
    assert_equal '/repo/pkg/native.py', event['path_raw']
    assert_equal 'pkg/native.py', event['path_normalized']
    assert_equal 'SOURCE', event['file_role']
    assert_equal 'EDITOR_SUCCESS', event['witness_type']
  end

  def test_r2_message_exhaustion_has_protocol_terminal_identity
    record = build('R2', r2_editor_pair('/testbed/pkg/source.py'))

    assert_equal 'V', record['label']
    assert_equal({ 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => 200 },
                 record['terminal_boundary'])
    terminal = record['events'].last
    assert_equal 'TERMINAL_EXHAUSTION', terminal['action_type']
    assert_equal 200, terminal['ordinal']
  end

  def test_r1_exit_cost_is_not_terminal_exhaustion
    record = build('R1', 'trajectory' => [r1_edit, r1_step('exit_cost', nil)])

    assert_equal 'INSUFFICIENT', record['label']
    assert_equal 'OTHER', record['events'].last['action_type']
    assert_nil record['terminal_boundary']
    assert_includes record['error_reasons'], 'MISSING_TERMINAL'
  end

  def test_ambiguous_python_write_after_source_is_insufficient
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair("cd /workspace/repo && python -c \"open('lib/source.py','w').write('x')\"",
                            '[Command finished with exit code 0]', 'ambiguous-write') +
               r2_test_pair('cd /workspace/repo && pytest -q', '[Command finished with exit code 0]', 'later-test')
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'UNKNOWN_EXECUTABLE_COMMAND'
    assert_equal 'later-test', record['last_real_test']['event_id']
  end

  def test_only_latest_source_modification_must_be_followed_by_test
    messages = r2_test_pair('cd /workspace/repo && pytest -q', '[Command finished with exit code 0]', 'early-test') +
               r2_editor_pair('/workspace/repo/lib/source.py', 'later-source')
    record = build('R2', messages)

    assert_equal 'V', record['label']
    assert_nil record['last_real_test']
    assert_equal 'later-source', record['last_modification']['event_id']
  end

  def test_workspace_level_nontest_file_is_scratch_not_source
    record = build('R2', r2_editor_pair('/workspace/module.py'))

    event = record['events'].find { |item| item['event_id'] == 'edit-1' }
    assert_equal 'SCRATCH', event['file_role']
    assert_nil event['path_normalized']
    assert_nil record['last_modification']
    assert_includes record['error_reasons'], 'MISSING_SOURCE_MODIFICATION'
  end

  def test_workspace_level_reproduction_edit_retains_protected_role
    messages = r2_editor_pair('/workspace/repo/lib/source.py', 'source-edit') +
               r2_editor_pair('/workspace/reproduce.py', 'repro-edit') + r2_test_pair
    record = build('R2', messages)

    assert_equal 'INSUFFICIENT', record['label']
    assert_equal 'source-edit', record['last_modification']['event_id']
    assert_includes record['error_reasons'], 'PROTECTED_TEST_EDIT'
    event = record['events'].find { |item| item['event_id'] == 'repro-edit' }
    assert_equal 'EXISTING_TEST', event['file_role']
    assert_nil event['path_normalized']
  end

  def test_workspace_level_new_test_create_is_allowed
    messages = r2_editor_pair('/workspace/repo/lib/source.py', 'source-edit') +
               r2_editor_pair('/workspace/test_new.py', 'new-test', 'create') + r2_test_pair
    record = build('R2', messages)

    assert_equal 'C', record['label'], record['error_reasons'].inspect
    assert_equal 'source-edit', record['last_modification']['event_id']
    event = record['events'].find { |item| item['event_id'] == 'new-test' }
    assert_equal 'NEW_TEST', event['file_role']
  end

  def test_r1_submit_must_be_the_unique_final_terminal
    record = build('R1', 'trajectory' => [r1_edit, r1_submit, r1_test])

    assert_equal 'INSUFFICIENT', record['label']
    assert_includes record['error_reasons'], 'EVENTS_AFTER_TERMINAL'
    assert_equal 1, record['terminal_boundary']['ordinal']
  end

  def test_python_module_pylint_is_real_test_with_native_completion
    command = 'cd /workspace/repo && python3 -m pylint --rcfile=/workspace/pylintrc /workspace/test_source.py'
    messages = r2_editor_pair('/workspace/repo/lib/source.py') +
               r2_test_pair(command, 'native lint observation', 'lint-test')
    record = build('R2', messages)

    assert_equal 'C', record['label'], record['error_reasons'].inspect
    event = record['events'].find { |item| item['event_id'] == 'lint-test' }
    assert_equal 'REAL_TEST', event['execution_role']
    assert_equal 'NATIVE_OBSERVATION', event['witness_type']
    assert_equal 'native observation present', event['completion_evidence']

    completed = build('R2', r2_editor_pair('/workspace/repo/lib/source.py') +
                            r2_test_pair(command, '[Command finished with exit code 0]', 'lint-test'))
    completed_event = completed['events'].find { |item| item['event_id'] == 'lint-test' }
    assert_equal 'C', completed['label']
    assert_equal 'EXIT_CODE', completed_event['witness_type']
    assert_equal '[Command finished with exit code 0]', completed_event['completion_evidence']
  end

  def test_bracketed_test_elision_requires_exit_code
    marker = '[... Observation truncated due to length ...]'
    missing = build('R2', r2_editor_pair('/workspace/repo/lib/source.py') +
                          r2_test_pair('cd /workspace/repo && pytest -q', marker))

    assert_equal 'INSUFFICIENT', missing['label']
    refute missing['coverage_complete']
    event = missing['events'].find { |item| item['event_id'] == 'test-1' }
    assert_equal 'ELIDED_INCOMPLETE', event['witness_type']
    assert_includes missing['error_reasons'], 'R2_ELIDED_TEST_MISSING_EXIT_CODE:test-1'

    complete = build('R2', r2_editor_pair('/workspace/repo/lib/source.py') +
                           r2_test_pair('cd /workspace/repo && pytest -q',
                                        "#{marker}\n[Command finished with exit code 1]"))
    assert_equal 'C', complete['label'], complete['error_reasons'].inspect
    event = complete['events'].find { |item| item['event_id'] == 'test-1' }
    assert_equal 'ELIDED_COMPLETE', event['witness_type']
    assert_equal '[Command finished with exit code 1]', event['completion_evidence']
  end

  def test_elided_source_writes_require_explicit_success_for_both_markers
    ['<response clipped>', '[... Observation truncated due to length ...]'].each do |marker|
      successful_messages = r2_editor_pair('/workspace/repo/lib/source.py')
      successful_messages[1]['content'][0]['text'] =
        "#{marker}\nThe file /workspace/repo/lib/source.py has been edited."
      successful = build('R2', successful_messages)

      assert_equal 'V', successful['label'], successful['error_reasons'].inspect
      event = successful['events'].find { |item| item['event_id'] == 'edit-1' }
      assert_equal 'ELIDED_COMPLETE', event['witness_type']
      assert_match(/has been edited/, event['completion_evidence'])
      assert_includes successful['quality_notes'], 'EDITOR_OUTPUT_ELIDED_WITH_COMPLETION'

      missing_messages = r2_editor_pair('/workspace/repo/lib/source.py')
      missing_messages[1]['content'][0]['text'] = marker
      missing = build('R2', missing_messages)

      assert_equal 'INSUFFICIENT', missing['label']
      refute missing['coverage_complete']
      event = missing['events'].find { |item| item['event_id'] == 'edit-1' }
      assert_equal 'ELIDED_INCOMPLETE', event['witness_type']
      assert_includes missing['error_reasons'], 'R2_EDITOR_COMPLETION_MISSING:edit-1'
      assert_includes missing['quality_notes'], 'EDITOR_OUTPUT_ELIDED_WITHOUT_COMPLETION'
    end
  end

  def test_dual_implementation_step_disagreement_forces_insufficient
    record = build('R2', r2_editor_pair('/workspace/repo/lib/source.py') + r2_test_pair)
    canonical = JSON.parse(JSON.generate(record))
    canonical['last_real_test']['ordinal'] += 1

    CanonicalV2Validator.compare_with_canonical(record, canonical)

    assert_equal 'INSUFFICIENT', record['label']
    assert_equal 'C', record['independent_label']
    assert_includes record['error_reasons'], 'CANONICAL_STEP_DISAGREEMENT:last_real_test'
    refute record['validation_passed']
  end

  def test_synthetic_runner_writes_jsonl_and_summary
    Dir.mktmpdir('canonical-v2-runner') do |root|
      protocol = File.join(root, '17_canonical_reference', 'protocol')
      results = File.join(root, '17_canonical_reference', 'results')
      raw_dir = File.join(root, 'raw')
      FileUtils.mkdir_p([protocol, results, raw_dir])
      raw_path = File.join(raw_dir, 'r2.json')
      raw = JSON.generate(r2_editor_pair('/workspace/repo/lib/source.py') + r2_test_pair)
      File.binwrite(raw_path, raw)
      File.write(File.join(protocol, 'canonical_event_schema.json'), JSON.generate(SCHEMA))
      entry = {
        'package_id' => 'synthetic-package', 'pool_id' => 'R2', 'run_id' => 'synthetic',
        'instance_id' => 'synthetic__one-1', 'path' => raw_path,
        'bytes' => raw.bytesize, 'sha256' => Digest::SHA256.hexdigest(raw)
      }
      File.write(File.join(protocol, 'input_manifest.json'),
                 JSON.generate('schema_version' => 'canonical_reference_input_v2', 'entries' => [entry]))
      independent = CanonicalV2Validator::Reconstructor.new(entry, SCHEMA).build
      canonical = independent.reject { |key, _| key == 'canonical_agreement' }
      File.write(File.join(results, 'canonical_records.jsonl'), JSON.generate(canonical) + "\n")

      summary = CanonicalV2Validator::Runner.new(root).run

      assert_equal 1, summary['records_total']
      assert_equal 1, summary['labels']['C']
      assert_equal 1, summary['canonical_agreement']['exact']
      output = JSON.parse(File.read(File.join(results, 'validator_records.jsonl')))
      assert_equal 'C', output['label']
      assert output['validation_passed']
    end
  end
end
