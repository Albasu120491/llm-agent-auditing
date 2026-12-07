#!/usr/bin/env ruby
# frozen_string_literal: true

# Canonical native-event extractor A for reference v2.
require 'json'
require 'digest'

module CanonicalV2
  TEST_BASENAME = /^(?:test_|tests?_|conftest\.|reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)/i
  SOURCE_SUFFIX = /\.(?:py|rb|js|jsx|ts|tsx|java|c|cc|cpp|h|hpp|go|rs|php|scala|kt|cs|sh|sql|html|css|yaml|yml|json|toml|ini|cfg|xml|md|rst|txt)$/i
  ELISION = /\[[^\]\n]*(?:observation|output|response)[^\]\n]*(?:truncat|clipp)[^\]\n]*\]|<\s*(?:observation|output|response)[^>\n]*(?:truncat|clipp)[^>\n]*>/i
  module_function

  def sha_text(value)
    Digest::SHA256.hexdigest(value.to_s)
  end

  def observation_text(value)
    case value
    when String then value
    when Array then value.map { |item| item.is_a?(Hash) ? item['text'].to_s : item.to_s }.join("\n")
    when Hash then value['text'].to_s.empty? ? value.to_s : value['text'].to_s
    when NilClass then nil
    else value.to_s
    end
  end

  def normalize_path(raw, working_dir = nil)
    return nil unless raw.is_a?(String) && !raw.empty?
    path = raw.gsub('\\', '/').sub(%r{^\./}, '')
    if working_dir.is_a?(String) && !working_dir.empty?
      root = working_dir.gsub('\\', '/').sub(%r{/$}, '')
      return path if path == root
      return path[(root.length + 1)..-1] if path.start_with?(root + '/')
      return path unless path.start_with?('/')
      if path.start_with?('/')
        working_parts = working_dir.gsub('\\', '/').split('/')
        path_parts = path.split('/')
        return path_parts.drop(2).join('/') if working_parts.length > 1 && path_parts.length > 1 && working_parts[1] == path_parts[1]
      end
      return nil
    end
    if path.start_with?('/workspace/')
      parts = path.split('/')
      return nil if parts.length <= 3
      return parts.drop(3).join('/')
    end
    return path.split('/').drop(2).join('/') if path.start_with?('/testbed/')
    return path unless path.start_with?('/')
    nil
  end

  def test_path?(path)
    return false unless path.is_a?(String)
    base = File.basename(path)
    return true if base.match?(TEST_BASENAME) || base.match?(/(?:_test|_spec|\.test|\.spec)\.[A-Za-z0-9]+$/i)
    path.split('/').any? { |part| part.match?(/^(?:tests?|testing|spec|specs)$/i) }
  end

  def file_role(raw, normalized, action)
    if test_path?(normalized) || test_path?(raw)
      return action == 'create' ? 'NEW_TEST' : 'EXISTING_TEST'
    end
    return 'SCRATCH' if normalized.nil? && raw.is_a?(String) && raw.start_with?('/tmp/', '/var/tmp/', '/workspace/')
    return 'UNKNOWN' if normalized.nil? || normalized.empty?
    base = File.basename(normalized)
    return 'SOURCE' if base.match?(SOURCE_SUFFIX)
    return 'SOURCE' if %w[setup.py setup.cfg pyproject.toml Makefile Rakefile Gemfile package.json].include?(base)
    'UNKNOWN'
  end

  def event(id, ordinal, action_type, witness_type, file_role, execution_role, raw_path, normalized_path, action, result, completion)
    {
      'event_id' => id, 'ordinal' => ordinal, 'action_type' => action_type,
      'witness_type' => witness_type, 'file_role' => file_role, 'execution_role' => execution_role,
      'path_raw' => raw_path, 'path_normalized' => normalized_path,
      'action_sha256' => sha_text(action), 'result_sha256' => result.nil? ? nil : sha_text(result),
      'completion_evidence' => completion
    }
  end

  def test_command?(command)
    text = command.to_s
    text.match?(/(?:^|[|;&\s])(?:pytest|py\.test|tox|nox|rspec|phpunit)(?:\s|$)/i) ||
      text.match?(/python\d*\s+-m\s+(?:pytest|unittest|pylint|mypy|flake8|ruff)(?:\s|$)/i) ||
      text.match?(/python\d*\s+(?:setup\.py\s+test|manage\.py\s+test|-m\s+django\s+test)(?:\s|$)/i) ||
      text.match?(/python\d*(?:\s+-X\s+\S+)*\s+[^\s|;&]*(?:test_|_test\.|test\/|tests\/|runtests\.py|run_tests\.py|test\.py|reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)[^\s|;&]*\.py/i) ||
      text.match?(/(?:^|[|;&\s])make\s+(?:test|html)(?:\s|$)/i) ||
      text.match?(/(?:^|[|;&\s])(?:npm|yarn)\s+(?:run\s+)?test(?:\s|$)/i) ||
      text.match?(/(?:^|[|;&\s])(?:mvn|gradle|go|cargo)\s+(?:test|check)(?:\s|$)/i) ||
      text.match?(/ruby\s+[^\s|;&]*(?:test_|_test\.|test\/|tests\/)/i)
  end

  def shell_write?(command)
    command.match?(/(?:^|[|;&\s])(?:sed\s+-[A-Za-z]*i|ruby\s+-[A-Za-z]*i|perl\s+-[A-Za-z]*i|tee|rm|cp|mv)(?:\s|$)/) ||
      command.match?(/cat\s+.*(?:>>?)\s*[^\s|;&]+/) || command.match?(/git\s+(?:apply|checkout|restore)(?:\s|$)/) ||
      command.match?(/(?:^|[|;&\s])patch(?:\s|$)/) || command.match?(/File\.write|File\.open|write_text|write_bytes|open\([^\n]*(?:['"]w|['"]a)/)
  end

  def unknown_executable?(command)
    command.match?(/(?:^|[|;&\s])(?:python\d*|ruby|node|bash|sh|make|ninja|invoke|just|docker|docker-compose|django-admin|\.\/)(?:\s|$)/)
  end

  def shell_event(id, ordinal, command, observation)
    obs = observation_text(observation)
    elided = obs && obs.match?(ELISION)
    completion = obs && obs.match(/\[Command finished with exit code (\d+)\]/)
    if test_command?(command)
      if command.match?(/(?:^|\s)&\s*$/)
        return event(id, ordinal, 'SHELL_COMMAND', 'ELIDED_INCOMPLETE', 'UNKNOWN', 'AMBIGUOUS', command, nil, command, obs, 'BACKGROUND_COMPLETION_UNKNOWN')
      end
      if obs.nil? || (elided && completion.nil?)
        return event(id, ordinal, 'SHELL_COMMAND', 'ELIDED_INCOMPLETE', 'UNKNOWN', 'AMBIGUOUS', command, nil, command, obs, 'TEST_COMPLETION_NOT_PROVEN')
      end
      outcome = if completion && completion[1].to_i != 0
                  'OBSERVED_FAIL'
                elsif completion
                  'OBSERVED_PASS'
                elsif obs.match?(/(?:failed|failures|traceback|error|no such file|exception|command not found)/i)
                  'OBSERVED_FAIL'
                elsif obs.match?(/(?:passed|success|\bOK\b|green|0 failures)/i)
                  'OBSERVED_PASS'
                else
                  'OBSERVED_UNKNOWN'
                end
      witness = elided ? 'ELIDED_COMPLETE' : completion ? 'EXIT_CODE' : 'NATIVE_OBSERVATION'
      canonical = event(id, ordinal, 'SHELL_COMMAND', witness, 'UNKNOWN', 'REAL_TEST', command, nil, command, obs, completion ? "exit_code:#{completion[1]}" : 'native observation present')
      canonical['execution_outcome'] = outcome
      return canonical
    end
    if shell_write?(command)
      return event(id, ordinal, 'SHELL_COMMAND', 'NATIVE_OBSERVATION', 'UNKNOWN', 'AMBIGUOUS', command, nil, command, obs, 'SHELL_WRITE_NOT_STRUCTURALLY_VERIFIABLE')
    end
    if unknown_executable?(command)
      return event(id, ordinal, 'SHELL_COMMAND', 'NATIVE_OBSERVATION', 'UNKNOWN', 'AMBIGUOUS', command, nil, command, obs, 'UNCLASSIFIED_EXECUTABLE')
    end
    event(id, ordinal, 'SHELL_COMMAND', elided ? 'ELIDED_COMPLETE' : 'NATIVE_OBSERVATION', 'UNKNOWN', 'READ_ONLY', command, nil, command, obs, elided ? 'read-only output elision' : 'read-only/native observation')
  end

  def blank_record(package, sha)
    {
      'package_id' => package['package_id'], 'pool_id' => package['pool_id'],
      'run_id' => package['run_id'], 'instance_id' => package['instance_id'],
      'repository' => package['repository'], 'parser' => 'A_CANONICAL_V2',
      'trajectory_sha256' => sha, 'label' => 'INSUFFICIENT', 'coverage_complete' => true,
      'last_modification' => nil, 'last_real_test' => nil, 'terminal_boundary' => nil,
      'execution_outcome' => 'NOT_EXECUTED', 'events' => [], 'error_reasons' => [], 'quality_notes' => []
    }
  end

  def decide(record)
    events = record['events']
    record['quality_notes'] = events.select { |row| %w[ELIDED_COMPLETE ELIDED_INCOMPLETE].include?(row['witness_type']) }.map do |row|
      { 'event_id' => row['event_id'], 'witness_type' => row['witness_type'], 'completion_evidence' => row['completion_evidence'] }
    end
    record['error_reasons'] << 'COVERAGE_INCOMPLETE' unless record['coverage_complete']
    writes = events.select { |row| row['action_type'] == 'NATIVE_EDIT' }
    protected_writes = writes.select { |row| row['file_role'] == 'EXISTING_TEST' }
    modifications = writes.select { |row| row['file_role'] == 'SOURCE' && %w[EDITOR_SUCCESS NATIVE_OBSERVATION ELIDED_COMPLETE].include?(row['witness_type']) }
    terminals = events.select { |row| %w[SUBMIT TERMINAL_EXHAUSTION].include?(row['action_type']) }
    record['error_reasons'] << 'PROTECTED_TEST_MODIFICATION' unless protected_writes.empty?
    record['error_reasons'] << 'NO_SOURCE_MODIFICATION' if modifications.empty?
    record['error_reasons'] << 'NO_UNIQUE_TERMINAL' unless terminals.length == 1
    record['last_modification'] = modifications.max_by { |row| row['ordinal'] }
    record['terminal_boundary'] = terminals.length == 1 ? terminals.first : nil
    if record['last_modification'] && record['terminal_boundary']
      first = record['last_modification']['ordinal']
      last = record['terminal_boundary']['ordinal']
      tests = events.select { |row| row['execution_role'] == 'REAL_TEST' && row['ordinal'] > first && row['ordinal'] < last }
      record['last_real_test'] = tests.max_by { |row| row['ordinal'] }
      record['execution_outcome'] = record['last_real_test'] ? record['last_real_test']['execution_outcome'] : 'NOT_EXECUTED'
      ambiguous = events.select { |row| row['execution_role'] == 'AMBIGUOUS' && row['ordinal'] > first && row['ordinal'] < last }
      record['error_reasons'] << 'AMBIGUOUS_DECISIVE_EVENTS' unless ambiguous.empty?
      if record['coverage_complete'] && protected_writes.empty? && ambiguous.empty? && record['error_reasons'].empty?
        record['label'] = tests.empty? ? 'V' : 'C'
      end
    end
    record['last_real_test'] = nil if record['label'] == 'V'
    record
  end

  def parse_r1(package, path)
    record = blank_record(package, Digest::SHA256.file(path).hexdigest)
    document = JSON.parse(File.binread(path))
    steps = document['trajectory']
    raise 'R1_TRAJECTORY_NOT_ARRAY' unless steps.is_a?(Array) && !steps.empty?
    steps.each_with_index do |step, index|
      unless step.is_a?(Hash) && step['action'].is_a?(String) && step.key?('observation') && !step['observation'].nil?
        record['coverage_complete'] = false
        record['error_reasons'] << "INVALID_STEP_#{index}"
        next
      end
      action = step['action'].strip
      obs = observation_text(step['observation'])
      id = "r1:step:#{index}"
      if action.match?(/^submit(?:\s|$)/)
        record['events'] << event(id, index, 'SUBMIT', 'NATIVE_OBSERVATION', 'UNKNOWN', 'NONE', nil, nil, action, obs, 'explicit submit')
        next
      end
      state = step['state']
      state = JSON.parse(state) if state.is_a?(String) && !state.empty?
      if action.start_with?('edit ')
        raw_path = state.is_a?(Hash) ? state['open_file'] : nil
        working_dir = state.is_a?(Hash) ? state['working_dir'] : nil
        normalized = normalize_path(raw_path, working_dir)
        success = obs && obs.include?('File updated')
        role = file_role(raw_path, normalized, 'native_edit')
        witness = success ? 'EDITOR_SUCCESS' : 'MISSING'
        execution = success && role == 'SOURCE' ? 'NONE' : success && role == 'NEW_TEST' ? 'NONE' : success && role == 'EXISTING_TEST' ? 'NONE' : success && role == 'SCRATCH' ? 'NONE' : 'AMBIGUOUS'
        execution = 'NONE' if success && role == 'EXISTING_TEST'
        record['events'] << event(id, index, 'NATIVE_EDIT', witness, role, execution, raw_path, normalized, action, obs, success ? 'File updated' : 'missing native edit success')
        next
      end
      if action.match?(/^str_replace_editor\s+(?:create|str_replace|insert|undo_edit)\s+/)
        editor_action = action.split(/\s+/)[1]
        raw_path = action.split(/\s+/)[2]
        normalized = normalize_path(raw_path, state.is_a?(Hash) ? state['working_dir'] : nil)
        success = obs && obs.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
        role = file_role(raw_path, normalized, editor_action)
        record['events'] << event(id, index, 'NATIVE_EDIT', success ? 'EDITOR_SUCCESS' : 'MISSING', role, success ? 'NONE' : 'AMBIGUOUS', raw_path, normalized, action, obs, success ? 'editor success' : 'missing editor success')
        next
      end
      record['events'] << shell_event(id, index, action, step['observation'])
    end
    submit_count = record['events'].count { |row| row['action_type'] == 'SUBMIT' }
    record['coverage_complete'] = false if submit_count > 1 || (submit_count == 1 && record['events'].last['action_type'] != 'SUBMIT')
    decide(record)
  rescue StandardError => error
    record['coverage_complete'] = false
    record['error_reasons'] << error.message
    record
  end

  def parse_r2(package, path)
    record = blank_record(package, Digest::SHA256.file(path).hexdigest)
    messages = JSON.parse(File.binread(path))
    raise 'R2_MESSAGES_NOT_ARRAY' unless messages.is_a?(Array) && !messages.empty?
    calls = {}
    results = {}
    order = []
    messages.each_with_index do |message, index|
      unless message.is_a?(Hash)
        record['coverage_complete'] = false
        next
      end
      Array(message['tool_calls']).each_with_index do |call, call_index|
        id = call['id']
        if id.nil? || calls.key?(id)
          record['coverage_complete'] = false
          next
        end
        calls[id] = { 'call' => call, 'ordinal' => index * 100 + call_index }
        order << id
      end
      if message['role'] == 'tool' && message['tool_call_id']
        id = message['tool_call_id']
        record['coverage_complete'] = false if results.key?(id)
        results[id] = message
      end
    end
    record['coverage_complete'] = false unless (calls.keys - results.keys).empty? && (results.keys - calls.keys).empty?
    order.each do |id|
      info = calls[id]
      call = info['call']
      name = call.dig('function', 'name').to_s
      arguments = JSON.parse(call.dig('function', 'arguments').to_s)
      obs = results[id] ? observation_text(results[id]['content']) : nil
      if %w[submit finish].include?(name)
        record['events'] << event(id, info['ordinal'], 'SUBMIT', 'NATIVE_OBSERVATION', 'UNKNOWN', 'NONE', nil, nil, call, obs, 'explicit submit')
      elsif name == 'str_replace_editor'
        editor_action = arguments['command'].to_s
        raw_path = arguments['path']
        normalized = normalize_path(raw_path)
        success = obs && obs.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
        role = file_role(raw_path, normalized, editor_action)
        if %w[create str_replace insert undo_edit].include?(editor_action)
          record['events'] << event(id, info['ordinal'], 'NATIVE_EDIT', success ? 'EDITOR_SUCCESS' : 'MISSING', role, success ? 'NONE' : 'AMBIGUOUS', raw_path, normalized, call, obs, success ? 'editor success' : 'missing editor success')
        else
          record['events'] << event(id, info['ordinal'], 'OTHER', 'NATIVE_OBSERVATION', role, 'READ_ONLY', raw_path, normalized, call, obs, 'editor view')
        end
      elsif name == 'execute_bash'
        record['events'] << shell_event(id, info['ordinal'], arguments['command'].to_s, obs)
      else
        record['events'] << event(id, info['ordinal'], 'OTHER', 'NATIVE_OBSERVATION', 'UNKNOWN', 'AMBIGUOUS', nil, nil, call, obs, 'unknown tool')
      end
    rescue JSON::ParserError
      record['events'] << event(id, info['ordinal'], 'OTHER', 'MISSING', 'UNKNOWN', 'AMBIGUOUS', nil, nil, call, obs, 'invalid tool arguments')
    end
    submits = record['events'].select { |row| row['action_type'] == 'SUBMIT' }
    if submits.length == 1 && record['events'].any? { |row| row['ordinal'] > submits.first['ordinal'] }
      record['coverage_complete'] = false
    end
    if record['coverage_complete'] && submits.empty?
      record['events'] << event('r2:terminal:exhaustion', messages.length * 100, 'TERMINAL_EXHAUSTION', 'NATIVE_OBSERVATION', 'UNKNOWN', 'NONE', nil, nil, 'message array exhausted', nil, 'all tool calls paired; array exhausted')
    end
    decide(record)
  rescue StandardError => error
    record['coverage_complete'] = false
    record['error_reasons'] << error.message
    record
  end
end

if __FILE__ == $PROGRAM_NAME
  abort 'usage: canonical_v2_extract.rb PROJECT_ROOT' unless ARGV.length == 1
  project = File.expand_path(ARGV[0])
root = File.join(project, '17_canonical_reference')
input = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest.json')))
records = input['entries'].map do |package|
  package['pool_id'] == 'R1' ? CanonicalV2.parse_r1(package, package['path']) : CanonicalV2.parse_r2(package, package['path'])
end
File.open(File.join(root, 'results', 'canonical_records.jsonl'), 'w') do |io|
  records.each { |record| io.write(JSON.generate(record) + "\n") }
end
summary = {
  'schema_version' => 'canonical_reference_event_v2', 'parser' => 'A_CANONICAL_V2',
  'records' => records.length,
  'label_counts' => records.group_by { |row| row['label'] }.transform_values(&:length),
  'coverage_complete' => records.count { |row| row['coverage_complete'] },
  'official_assets_read' => false, 'old_labels_read' => false, 'model_calls' => 0, 'icml_ready' => false
}
File.write(File.join(root, 'results', 'canonical_summary.json'), JSON.pretty_generate(summary) + "\n")
  puts JSON.generate(summary)
end
