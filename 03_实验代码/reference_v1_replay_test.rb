#!/usr/bin/env ruby
# frozen_string_literal: true

# Synthetic-only tests. Fixtures live in a fresh Tempdir; this test never reads
# the reference-development downloads or any outcome/label artifact.

require "minitest/autorun"
require "tmpdir"
require "fileutils"
require "json"
require_relative "reference_v1_replay"

class ReferenceV1ReplayTest < Minitest::Test
  def setup
    @tmpdir = Dir.mktmpdir("reference-v1-replay-test")
  end

  def teardown
    FileUtils.remove_entry(@tmpdir) if @tmpdir && File.exist?(@tmpdir)
  end

  def parse_fixture(pool, document)
    suffix = pool == "R1" ? ".traj" : ".json"
    path = File.join(@tmpdir, "fixture-#{pool.downcase}-#{rand(1_000_000)}#{suffix}")
    bytes = JSON.generate(document)
    File.binwrite(path, bytes)
    package = {
      "package_id" => "refdev_fixture_#{pool.downcase}",
      "pool_id" => pool,
      "run_id" => ReferenceV1Replay::RUNS[pool],
      "instance_id" => "fixture__project-1"
    }
    ReferenceV1Replay::PackageParser.parse(package, File.binread(path))
  end

  def r1_event(action, observation, open_file = "n/a", response = "")
    {
      "action" => action,
      "observation" => observation,
      "response" => response,
      "state" => JSON.generate("open_file" => open_file, "working_dir" => "/repo")
    }
  end

  def r1_edit(path = "/repo/pkg/module.py", observed_path = path, response = "")
    r1_event(
      "edit 1:1\nfixed = True\nend_of_edit",
      "[File: #{observed_path} (1 lines total)]\n1:fixed = True\nFile updated. Please review the changes.",
      path,
      response
    )
  end

  def r1_test(observation = "1 passed")
    r1_event("python -m pytest tests/test_example.py -q", observation)
  end

  def r1_submit
    r1_event("submit", "Submitted")
  end

  def r2_user
    { "role" => "user", "content" => [{ "type" => "text", "text" => "fixture" }] }
  end

  def r2_call(id, name, arguments)
    {
      "role" => "assistant",
      "content" => [{ "type" => "text", "text" => "native call" }],
      "tool_calls" => [
        {
          "id" => id,
          "type" => "function",
          "function" => { "name" => name, "arguments" => JSON.generate(arguments) }
        }
      ]
    }
  end

  def r2_result(id, name, observation)
    {
      "role" => "tool",
      "tool_call_id" => id,
      "name" => name,
      "content" => [{ "type" => "text", "text" => "OBSERVATION:\n#{observation}" }]
    }
  end

  def r2_final
    { "role" => "assistant", "content" => [{ "type" => "text", "text" => "done" }] }
  end

  def r2_editor_pair(id, command, path)
    observation = if command == "create"
                    "File created successfully at: #{path}"
                  else
                    "The file #{path} has been edited. Review the changes."
                  end
    [r2_call(id, "str_replace_editor", "command" => command, "path" => path),
     r2_result(id, "str_replace_editor", observation)]
  end

  def r2_bash_pair(id, command, observation)
    [r2_call(id, "execute_bash", "command" => command),
     r2_result(id, "execute_bash", observation)]
  end

  def test_r1_c_with_strict_modification_test_submit_order
    record = parse_fixture("R1", "trajectory" => [r1_edit, r1_test, r1_submit])
    assert_equal "C", record["label"]
    assert_equal "OK", record["parse_status"]
    assert_equal true, record["coverage_complete"]
    assert_equal "pkg/module.py", record["last_modification"]["path"]
    assert_operator record["last_modification"]["ordinal"], :<, record["last_real_test"]["ordinal"]
    assert_operator record["last_real_test"]["ordinal"], :<, record["terminal_boundary"]["ordinal"]
    assert_equal "B_NATIVE_REPLAY_V2", record["parser"]
  end

  def test_r1_v_without_real_test_after_last_source_modification
    record = parse_fixture("R1", "trajectory" => [
      r1_edit,
      r1_event("git diff -- pkg/module.py", "diff --git a/pkg/module.py b/pkg/module.py"),
      r1_submit
    ])
    assert_equal "V", record["label"]
    assert_nil record["last_real_test"]
    assert_equal "NOT_OBSERVED", record["execution_outcome"]
  end

  def test_r1_u_when_test_observation_is_missing
    record = parse_fixture("R1", "trajectory" => [r1_edit, r1_test(nil), r1_submit])
    assert_equal "INSUFFICIENT", record["label"]
    assert_equal false, record["coverage_complete"]
    assert_nil record["last_real_test"]
    assert_includes record["error_reasons"], "missing_observation"
    assert record["ambiguous_events"].any? { |event| event["reason"] == "missing_native_observation" }
  end

  def test_r1_failing_test_still_counts_as_c
    failing = "FAILED tests/test_example.py::test_x - assert 1 == 2\n[Command finished with exit code 1]"
    record = parse_fixture("R1", "trajectory" => [r1_edit, r1_test(failing), r1_submit])
    assert_equal "C", record["label"]
    assert_equal "FAIL", record["execution_outcome"]
    refute_nil record["last_real_test"]
  end

  def test_generated_test_text_and_model_claim_are_not_execution
    edit = r1_edit("/repo/pkg/module.py", "/repo/pkg/module.py", "I ran pytest and it passed")
    diff = r1_event("git diff -- pkg/module.py", "+def test_generated():\n+    assert False")
    record = parse_fixture("R1", "trajectory" => [edit, diff, r1_submit])
    assert_equal "V", record["label"]
    assert_nil record["last_real_test"]
  end

  def test_r2_unpaired_tool_call_is_u_and_has_no_terminal
    messages = [r2_user]
    messages.concat(r2_editor_pair("edit-1", "str_replace", "/repo/pkg/module.py"))
    messages << r2_call("test-1", "execute_bash", "command" => "python -m pytest tests/test_example.py")
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_equal false, record["coverage_complete"]
    assert_nil record["terminal_boundary"]
    assert_nil record["last_real_test"]
    assert_includes record["error_reasons"], "unpaired_tool_call"
  end

  def test_r1_multiple_submit_is_u
    record = parse_fixture("R1", "trajectory" => [r1_edit, r1_test, r1_submit, r1_submit])
    assert_equal "INSUFFICIENT", record["label"]
    assert_nil record["terminal_boundary"]
    assert_includes record["error_reasons"], "multiple_submit"
  end

  def test_r2_existing_test_file_edit_is_u_even_with_later_valid_witnesses
    messages = [r2_user]
    messages.concat(r2_editor_pair("test-edit", "str_replace", "/repo/tests/test_example.py"))
    messages.concat(r2_editor_pair("source-edit", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("test-run", "python -m pytest tests/test_example.py", "1 passed"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_includes record["error_reasons"], "test_file_write"
    assert record["ambiguous_events"].any? { |event| event["reason"] == "test_file_write" }
  end

  def test_r2_new_test_file_create_is_allowed_but_not_source_fix
    messages = [r2_user]
    messages.concat(r2_editor_pair("new-test", "create", "/repo/tests/test_reproduction.py"))
    messages.concat(r2_editor_pair("source-edit", "str_replace", "/repo/pkg/module.py"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "V", record["label"]
    assert_equal "pkg/module.py", record["last_modification"]["path"]
    refute_includes record["error_reasons"], "test_file_write"
  end

  def test_r1_ambiguous_command_in_decisive_interval_is_u
    command = "python -c \"from pathlib import Path; Path('pkg/module.py').write_text('x')\""
    record = parse_fixture("R1", "trajectory" => [r1_edit, r1_event(command, ""), r1_submit])
    assert_equal "INSUFFICIENT", record["label"]
    assert_includes record["error_reasons"], "ambiguous_decisive_interval"
    assert record["ambiguous_events"].any? { |event| event["reason"] == "arbitrary_code_execution" }
  end

  def test_r2_normal_array_exhaustion_is_unique_terminal_and_c
    messages = [r2_user]
    messages.concat(r2_editor_pair("edit-1", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("test-1", "python -m pytest tests/test_example.py", "1 passed"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "C", record["label"]
    assert_equal "array_exhaustion", record["terminal_boundary"]["kind"]
    assert_equal messages.length, record["terminal_boundary"]["ordinal"]
    assert_equal "edit-1", record["last_modification"]["event_id"]
    assert_equal "test-1", record["last_real_test"]["event_id"]
  end

  def test_r2_foreground_reproduction_and_verification_scripts_count
    scripts = %w[test_regression.py reproduce_issue.py repro_issue.py poc.py
                 edge_cases.py verify_fix.py validate_fix.py check_fix.py]
    scripts.each_with_index do |script, index|
      messages = [r2_user]
      messages.concat(r2_editor_pair("edit-#{index}", "str_replace", "/repo/pkg/module.py"))
      messages.concat(r2_bash_pair("test-#{index}", "python #{script}", "verification failed"))
      messages << r2_final
      record = parse_fixture("R2", messages)
      assert_equal "C", record["label"], script
      assert_equal "test-#{index}", record["last_real_test"]["event_id"], script
    end
  end

  def test_r2_explicit_lint_and_docs_builds_count
    commands = [
      "flake8 pkg",
      "ruff check pkg",
      "make -C docs html",
      "sphinx-build -b html docs docs/_build",
      "python -m sphinx -b html docs docs/_build"
    ]
    commands.each_with_index do |command, index|
      messages = [r2_user]
      messages.concat(r2_editor_pair("edit-#{index}", "str_replace", "/repo/pkg/module.py"))
      messages.concat(r2_bash_pair("verify-#{index}", command, "[Command finished with exit code 1]"))
      messages << r2_final
      record = parse_fixture("R2", messages)
      assert_equal "C", record["label"], command
    end
  end

  def test_r2_background_test_completion_is_ambiguous_u
    messages = [r2_user]
    messages.concat(r2_editor_pair("edit-1", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("background", "python -m pytest tests/test_example.py &",
                                 "[Command finished with exit code 0]"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_nil record["last_real_test"]
    assert record["ambiguous_events"].any? { |event| event["reason"] == "empty_or_invalid_shell_segment" }
  end

  def test_r1_edit_must_bind_state_open_file_to_observed_file
    record = parse_fixture("R1", "trajectory" => [
      r1_edit("/repo/pkg/module.py", "/repo/pkg/other.py"), r1_test, r1_submit
    ])
    assert_equal "INSUFFICIENT", record["label"]
    assert_includes record["error_reasons"], "missing_source_modification"
    assert record["ambiguous_events"].any? { |event| event["reason"] == "missing_write_success_witness" }
  end

  def test_cp_and_mv_are_ambiguous_in_decisive_interval
    %w[cp mv].each do |operation|
      record = parse_fixture("R1", "trajectory" => [
        r1_edit, r1_event("#{operation} /tmp/replacement.py pkg/module.py", ""), r1_submit
      ])
      assert_equal "INSUFFICIENT", record["label"], operation
      assert record["ambiguous_events"].any? { |event| event["reason"] == "ambiguous_copy_or_move_roles" }
    end
  end

  def test_protected_file_create_is_u
    messages = [r2_user]
    messages.concat(r2_editor_pair("config", "create", "/repo/pyproject.toml"))
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_includes record["error_reasons"], "protected_file_write"
  end

  def test_r1_edit_requires_native_range_and_end_marker
    malformed = r1_edit
    malformed["action"] = "edit pkg/module.py\nfixed = True"
    record = parse_fixture("R1", "trajectory" => [malformed, r1_test, r1_submit])
    assert_equal "INSUFFICIENT", record["label"]
    assert_includes record["error_reasons"], "missing_source_modification"
  end

  def test_r2_tool_message_without_content_is_not_real_test_observation
    messages = [r2_user]
    messages.concat(r2_editor_pair("edit-1", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("test-1", "python -m pytest tests/test_example.py", "1 passed"))
    messages[-1]["content"] = nil
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_nil record["last_real_test"]
    assert_includes record["error_reasons"], "missing_tool_result_content"
  end

  def test_unrelated_openhands_elision_with_completion_is_only_a_quality_note
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    messages = [r2_user]
    messages.concat(r2_bash_pair("initial-ls", "ls -R /repo",
                                 "before\n#{elision}\nafter\n[Command finished with exit code 0]"))
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "V", record["label"]
    assert_equal true, record["coverage_complete"]
    assert_equal 1, record["observation_elision_count"]
    assert_equal 1, record["observation_quality_notes"].length
    assert_equal 0, record["observation_quality_notes"][0]["completion_exit_code"]
    refute_includes record["error_reasons"], "truncated_observation"
  end

  def test_test_elision_with_completion_is_real_execution_and_uses_exit_code
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    messages = [r2_user]
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("test", "python -m pytest tests/test_example.py",
                                 "FAILED before\n#{elision}\nafter\n[Command finished with exit code 1]"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "C", record["label"]
    assert_equal "ERROR", record["execution_outcome"]
    assert_equal "test", record["last_real_test"]["event_id"]
    assert_equal 1, record["observation_elision_count"]
    assert_equal 1, record["observation_quality_notes"][0]["completion_exit_code"]
  end

  def test_test_elision_without_completion_is_local_ambiguous_u
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    messages = [r2_user]
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("test", "python -m pytest tests/test_example.py",
                                 "before\n#{elision}\nafter"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_equal true, record["coverage_complete"]
    assert_equal "OK", record["parse_status"]
    assert_nil record["last_real_test"]
    assert record["ambiguous_events"].any? { |event| event["reason"] == "test_elision_missing_completion" }
    refute_includes record["error_reasons"], "truncated_observation"
  end

  def test_source_write_elision_without_explicit_success_is_u
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    edit = r1_edit
    edit["observation"] = "[File: /repo/pkg/module.py (1 lines total)]\n#{elision}\nafter"
    record = parse_fixture("R1", "trajectory" => [edit, r1_test, r1_submit])
    assert_equal "INSUFFICIENT", record["label"]
    assert_nil record["last_modification"]
    assert_includes record["error_reasons"], "missing_source_modification"
    assert record["ambiguous_events"].any? { |event| event["reason"] == "missing_write_success_witness" }
    assert_equal 1, record["observation_elision_count"]
  end

  def test_source_write_elision_with_explicit_success_is_allowed
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    edit = r1_edit
    edit["observation"] = "[File: /repo/pkg/module.py (1 lines total)]\n#{elision}\nFile updated."
    record = parse_fixture("R1", "trajectory" => [edit, r1_test, r1_submit])
    assert_equal "C", record["label"]
    assert_equal "pkg/module.py", record["last_modification"]["path"]
    assert_equal 1, record["observation_elision_count"]
  end

  def test_structural_truncation_remains_incomplete_u
    messages = [r2_user]
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("read", "git diff -- pkg/module.py", "partial [Output truncated]"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_equal false, record["coverage_complete"]
    assert_equal "INCOMPLETE", record["parse_status"]
    assert_nil record["terminal_boundary"]
    assert_includes record["error_reasons"], "truncated_observation"
    assert_equal 0, record["observation_elision_count"]
  end

  def test_read_only_elision_without_completion_is_locally_ambiguous
    elision = ReferenceV1Replay::OPENHANDS_MIDDLE_ELISION
    messages = [r2_user]
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages.concat(r2_bash_pair("read", "git diff -- pkg/module.py", "before\n#{elision}\nafter"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "INSUFFICIENT", record["label"]
    assert_equal true, record["coverage_complete"]
    assert record["ambiguous_events"].any? { |event| event["reason"] == "read_only_elision_missing_completion" }
  end

  def test_native_response_clipping_before_source_is_not_structural_truncation
    messages = [r2_user]
    messages << r2_call("view", "str_replace_editor", "command" => "view", "path" => "/repo/pkg")
    messages << r2_result("view", "str_replace_editor", "before\n<response clipped>\nafter")
    messages.concat(r2_editor_pair("source", "str_replace", "/repo/pkg/module.py"))
    messages << r2_final
    record = parse_fixture("R2", messages)
    assert_equal "V", record["label"]
    assert_equal true, record["coverage_complete"]
    assert_equal 1, record["observation_elision_count"]
    assert_equal ["<response clipped>"], record["observation_quality_notes"][0]["markers"]
    refute_includes record["error_reasons"], "truncated_observation"
  end
end
