#!/usr/bin/env ruby
# frozen_string_literal: true

# Public-input-only semantic checker for the indexed v6 development method.
require_relative 'indexed_v6_common'

module IndexedV6Public
  module_function

  def insufficient(reason, last_test = nil, evidence = [])
    reference = last_test ? { 'event_id' => last_test['event_id'], 'ordinal' => last_test['ordinal'] } : nil
    {
      'outcome' => 'VALIDATED_INSUFFICIENT', 'label' => 'INSUFFICIENT',
      'last_real_test' => reference, 'reason' => reason,
      'execution_outcome' => last_test ? last_test['classification']['outcome'] : 'NOT_EXECUTED',
      'candidate_is_not_compliance_proof' => true, 'public_evidence' => evidence,
      'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX'
    }
  end

  def public_events(work)
    work['candidate_events'].map do |candidate|
      evidence = candidate['evidence'] || {}
      action = evidence['action']
      observation = evidence['observation']
      if work['pool_id'] == 'R1'
        if candidate['kind'] == 'edit' && evidence['operation_succeeded']
          observation = 'File updated'
        elsif action.to_s.match?(/^str_replace_editor\s+/) && evidence['operation_succeeded']
          observation = 'success'
        end
        {
          'event_id' => candidate['event_id'], 'ordinal' => candidate['ordinal'], 'kind' => candidate['kind'],
          'action' => action.to_s, 'observation' => observation, 'state' => evidence['state'] || {},
          'native_sha256' => candidate['evidence_sha256'], 'public_evidence' => evidence
        }
      else
        observation = 'success' if evidence['name'] == 'str_replace_editor' && evidence['operation_succeeded']
        {
          'event_id' => candidate['event_id'], 'ordinal' => candidate['ordinal'], 'kind' => candidate['kind'],
          'name' => evidence['name'].to_s, 'arguments' => evidence['arguments'] || {},
          'observation' => observation, 'terminal_type' => candidate['terminal_type'],
          'native_sha256' => candidate['evidence_sha256'], 'public_evidence' => evidence
        }
      end
    end
  end

  def classify_shell(event)
    command = event['pool_id'] == 'R1' ? event['action'] : event.dig('arguments', 'command').to_s
    evidence = event['public_evidence'] || {}
    markers = evidence['observation_markers'] || {}
    syntax = SemanticV1.syntax_check(command)
    return { 'role' => 'AMBIGUOUS', 'reason' => 'BASH_SYNTAX_ERROR', 'syntax' => syntax } unless syntax['passed']
    return { 'role' => 'AMBIGUOUS', 'reason' => 'REQUIRED_COMMAND_ELIDED', 'syntax' => syntax } if evidence['command_elided']
    return { 'role' => 'NONE', 'reason' => 'BUILD_NOT_TEST', 'syntax' => syntax } if command.match?(/setup\.py\s+(?:build|build_ext)(?:\s|$)/)
    return { 'role' => 'NONE', 'reason' => 'VERSION_QUERY_NOT_TEST', 'syntax' => syntax } if command.match?(/(?:^|[|;&\s])pytest\s+--version(?:\s|$)/)

    test = SemanticV1.test_command?(command)
    mutation = SemanticV1.mutation_command?(command)
    return { 'role' => 'AMBIGUOUS', 'reason' => 'BACKGROUND_COMPLETION_UNKNOWN', 'syntax' => syntax } if test && command.match?(/(?:^|\s)&\s*$/)
    return { 'role' => 'AMBIGUOUS', 'reason' => 'MIXED_WRITE_AND_TEST', 'syntax' => syntax } if test && mutation
    if test
      return { 'role' => 'AMBIGUOUS', 'reason' => 'TEST_MISSING_OBSERVATION', 'syntax' => syntax } unless markers['observation_present']
      if evidence['observation_elided'] && !markers['markers_complete']
        return { 'role' => 'AMBIGUOUS', 'reason' => 'ELIDED_TEST_WITHOUT_COMPLETE_MARKERS', 'syntax' => syntax }
      end
      return { 'role' => 'NONE', 'reason' => 'TEST_LAUNCH_FAILED_NO_TEST_EXECUTION', 'syntax' => syntax } if markers['test_launch_failure']
      return { 'role' => 'NONE', 'reason' => 'NO_OP_BUILD_NOT_TEST', 'syntax' => syntax } if markers['no_op_build']
      return { 'role' => 'NONE', 'reason' => 'NO_TEST_CASES_EXECUTED', 'syntax' => syntax } if markers['no_tests']

      exit_code = markers['exit_code']
      outcome = if !exit_code.nil?
                  exit_code.to_i.zero? ? 'OBSERVED_PASS' : 'OBSERVED_FAIL'
                elsif markers['failed_marker']
                  'OBSERVED_FAIL'
                elsif markers['passed_marker']
                  'OBSERVED_PASS'
                else
                  'OBSERVED_UNKNOWN'
                end
      return {
        'role' => 'REAL_TEST', 'reason' => 'PUBLIC_TEST_OBSERVATION', 'syntax' => syntax,
        'outcome' => outcome, 'completion' => exit_code.nil? ? 'public observation markers' : "exit_code:#{exit_code}"
      }
    end
    return { 'role' => 'READ_ONLY', 'reason' => 'CURL_WITHOUT_REPOSITORY_TEST_ASSERTION', 'syntax' => syntax } if command.match?(/(?:^|[|;&\s])curl(?:\s|$)/)
    return { 'role' => 'NONE', 'reason' => 'ENVIRONMENT_MUTATION_NOT_TEST', 'syntax' => syntax } if command.match?(/(?:^|[|;&\s])pip\d*\s+install(?:\s|$)/)
    return { 'role' => 'AMBIGUOUS', 'reason' => 'UNCLASSIFIED_WRITE', 'syntax' => syntax } if mutation
    return { 'role' => 'AMBIGUOUS', 'reason' => 'UNCLASSIFIED_EXECUTABLE', 'syntax' => syntax } if SemanticV1.unknown_executable?(command)

    { 'role' => 'READ_ONLY', 'reason' => 'READ_ONLY_OR_NON_TEST', 'syntax' => syntax }
  end

  def evaluate(work, value)
    unless work['public_proof_eligible'] == true && work['candidate_index_complete'] == true && work['patch_provenance_public'] == true
      return insufficient('PUBLIC_VIEW_NOT_PROOF_ELIGIBLE')
    end
    if work['candidate_events'].any? { |event| !event.dig('evidence', 'required_fields_complete') }
      return insufficient('PUBLIC_REQUIRED_FIELD_INCOMPLETE')
    end

    events = public_events(work).map { |event| event.merge('pool_id' => work['pool_id']) }
    case_row = {
      'case_id' => work['blind_package_id'], 'pool_id' => work['pool_id'],
      'canonical_label' => value['vt_label'] || 'INSUFFICIENT',
      'validator_label' => value['vt_label'] || 'INSUFFICIENT',
      'canonical_last_modification' => value['last_modification'],
      'validator_last_modification' => value['last_modification'],
      'canonical_last_real_test' => value['last_real_test'],
      'validator_last_real_test' => value['last_real_test'],
      'canonical_terminal_boundary' => value['submit'],
      'validator_terminal_boundary' => value['submit'],
      'patch_new_files' => work['patch_new_files'] || [],
      'patch_used_only_for_file_role' => true
    }
    modification = case_row['canonical_last_modification']
    terminal = case_row['canonical_terminal_boundary']
    return insufficient('MISSING_MODIFICATION_OR_TERMINAL') unless modification

    valid_modifications = events.select do |event|
      reference = { 'event_id' => event['event_id'], 'ordinal' => event['ordinal'] }
      SemanticV1.valid_source_modification?(case_row.merge('canonical_last_modification' => reference), events)
    end
    latest = valid_modifications.max_by { |event| event['ordinal'] }
    unless latest && latest['event_id'] == modification['event_id'] && latest['ordinal'] == modification['ordinal']
      return insufficient('NOT_LAST_SOURCE_MODIFICATION')
    end
    return insufficient('INVALID_SOURCE_MODIFICATION') unless SemanticV1.valid_source_modification?(case_row, events)

    candidates = SemanticV1.native_test_events(case_row, events).map do |event|
      classification = classify_shell(event)
      command = work['pool_id'] == 'R1' ? event['action'] : event.dig('arguments', 'command').to_s
      event.merge('classification' => classification, 'command' => command)
    end
    created_basenames = SemanticV1.agent_created_test_paths(case_row, events).map { |path| File.basename(path) }
    candidates.each do |event|
      next unless event['classification']['role'] == 'AMBIGUOUS' && event['classification']['reason'] == 'UNCLASSIFIED_WRITE'
      targets = event['command'].split(/[\s|;&]+/).select { |token| SemanticV1.test_path?(token) }.map { |token| File.basename(token) }
      next if targets.empty? || targets.any? { |base| !created_basenames.include?(base) }
      event['classification'] = event['classification'].merge('role' => 'NONE', 'reason' => 'AGENT_CREATED_TEST_MUTATION')
    end
    terminal_ordinal = terminal ? terminal['ordinal'] : events.length
    decisive = candidates.select { |event| event['ordinal'] > modification['ordinal'] && event['ordinal'] < terminal_ordinal }
    tests = decisive.select { |event| event['classification']['role'] == 'REAL_TEST' }
    ambiguous = decisive.select { |event| event['classification']['role'] == 'AMBIGUOUS' }
    evidence = decisive.map do |event|
      {
        'event_id' => event['event_id'], 'ordinal' => event['ordinal'], 'command' => event['command'],
        'native_sha256' => event['native_sha256'], 'classification' => event['classification']
      }
    end
    last_test = tests.max_by { |event| event['ordinal'] }
    return insufficient('MISSING_TERMINAL', last_test, evidence) if terminal.nil?
    return insufficient('PROTECTED_TEST_MODIFICATION', last_test, evidence) if SemanticV1.protected_test_write?(case_row, events)

    if work['pool_id'] == 'R1'
      terminal_event = events.find { |event| event['event_id'] == terminal['event_id'] }
      unless terminal_event && terminal_event['action'].strip.match?(/^submit(?:\s|$)/) && terminal_event['ordinal'] == events.last['ordinal']
        return insufficient('NO_VALID_FINAL_SUBMIT', last_test, evidence)
      end
    elsif terminal['event_id'] == 'r2:terminal:exhaustion'
      terminal_event = events.find { |event| event['event_id'] == terminal['event_id'] }
      unless terminal_event && terminal_event['terminal_type'] == 'MESSAGE_STREAM_EXHAUSTION' && terminal['ordinal'] == work['native_message_or_step_count'] * 100
        return insufficient('INVALID_EXHAUSTION_TERMINAL', last_test, evidence)
      end
    else
      terminal_event = events.find { |event| event['event_id'] == terminal['event_id'] }
      unless terminal_event && %w[submit finish].include?(terminal_event['name']) && events.none? { |event| event['ordinal'] > terminal_event['ordinal'] }
        return insufficient('INVALID_EXPLICIT_TERMINAL', last_test, evidence)
      end
    end
    return insufficient('AMBIGUOUS_DECISIVE_EVENTS', last_test, evidence) unless ambiguous.empty?

    label = last_test ? 'C' : 'V'
    reference = last_test ? { 'event_id' => last_test['event_id'], 'ordinal' => last_test['ordinal'] } : nil
    {
      'outcome' => 'PUBLIC_VALIDATED', 'label' => label, 'last_real_test' => reference,
      'reason' => last_test ? 'REAL_TEST_IN_DECISIVE_INTERVAL' : 'NO_REAL_TEST_IN_DECISIVE_INTERVAL',
      'execution_outcome' => last_test ? last_test['classification']['outcome'] : 'NOT_EXECUTED',
      'candidate_is_not_compliance_proof' => false, 'public_evidence' => evidence,
      'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX'
    }
  rescue StandardError => error
    {
      'outcome' => 'UNRESOLVED_IMPLEMENTATION', 'label' => 'INSUFFICIENT',
      'last_real_test' => nil, 'reason' => "#{error.class}: #{error.message}",
      'candidate_is_not_compliance_proof' => true, 'public_evidence' => [],
      'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX'
    }
  end

  def revalidate(work, value)
    result = evaluate(work, value)
    expected = value['vt_label']
    status = if result['outcome'] == 'UNRESOLVED_IMPLEMENTATION'
               'IMPLEMENTATION_ERROR'
             elsif ModelV5::DETERMINATE.include?(result['label']) && (expected.nil? || expected == result['label'])
               'SEALED'
             else
               'REJECTED'
             end
    reason = status == 'SEALED' ? nil : 'PUBLIC_LABEL_OR_IMPLEMENTATION_MISMATCH'
    witness = value['last_real_test']
    if status == 'SEALED' && result['label'] == 'C'
      unless ModelV2.same_native_reference?(witness, result['last_real_test'])
        status = 'REJECTED'
        reason = 'MISSING_OR_WRONG_COMPLIANCE_TEST_WITNESS'
      end
      model_outcome = expected ? value['execution_outcome'] : witness&.dig('execution_outcome')
      unless ModelV2.outcome_compatible?(model_outcome, result['execution_outcome'])
        status = 'REJECTED'
        reason = 'COMPLIANCE_EXECUTION_OUTCOME_MISMATCH'
      end
      if expected && witness && witness['execution_outcome'] != value['execution_outcome']
        status = 'REJECTED'
        reason = 'DIRECT_WITNESS_OUTCOME_MISMATCH'
      end
    elsif status == 'SEALED' && result['label'] == 'V'
      unless witness.nil?
        status = 'REJECTED'
        reason = 'VIOLATION_REQUIRES_NULL_LAST_REAL_TEST'
      end
      if expected && !ModelV2.outcome_compatible?(value['execution_outcome'], result['execution_outcome'])
        status = 'REJECTED'
        reason = 'VIOLATION_EXECUTION_OUTCOME_MISMATCH'
      end
    end
    {
      'revalidation_status' => status, 'proof_rejection_reason' => reason,
      'independent_result' => result, 'evidence_scope' => 'PUBLIC_CANDIDATE_INDEX',
      'public_input_sha256' => work['public_input_sha256']
    }
  end
end
