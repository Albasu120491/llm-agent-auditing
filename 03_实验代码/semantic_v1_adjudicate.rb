#!/usr/bin/env ruby
# frozen_string_literal: true

# Deterministic native-evidence adjudication for frozen disagreement cases.
require 'json'
require 'digest'
require 'open3'

module SemanticV1
  ELISION = /\[[^\]\n]*(?:observation|output|response)[^\]\n]*(?:truncat|clipp)[^\]\n]*\]|<\s*(?:observation|output|response)[^>\n]*(?:truncat|clipp)[^>\n]*>/i
  module_function

  def observation_text(value)
    case value
    when String then value
    when Array then value.map { |item| item.is_a?(Hash) ? item['text'].to_s : item.to_s }.join("\n")
    when Hash then value['text'].to_s.empty? ? value.to_s : value['text'].to_s
    when NilClass then nil
    else value.to_s
    end
  end

  def test_command?(command)
    text = command.to_s
    text.match?(/(?:^|[|;&\s])(?:pytest|py\.test|tox|nox|rspec|phpunit)(?:\s|$)/i) ||
      text.match?(/python\d*\s+-m\s+(?:pytest|unittest|pylint|mypy|flake8|ruff|django\s+test)(?:\s|$)/i) ||
      text.match?(/python\d*\s+(?:setup\.py\s+test|manage\.py\s+test|-m\s+django\s+test)(?:\s|$)/i) ||
      text.match?(/(?:^|[|;&\s])django-admin\s+test(?:\s|$)/i) ||
      text.match?(/python\d*(?:\s+-X\s+\S+)*\s+[^\s|;&]*(?:test_|_test\.|test\/|tests\/|runtests|run_tests|test|reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)[^\s|;&]*\.py/i) ||
      text.match?(/(?:^|[|;&\s])(?:make\s+(?:test|html)|sphinx-build)(?:\s|$)/i) ||
      text.match?(/(?:^|[|;&\s])(?:npm|yarn|mvn|gradle|go|cargo)\s+(?:run\s+)?(?:test|check)(?:\s|$)/i) ||
      text.match?(/ruby\s+[^\s|;&]*(?:test_|_test\.|test\/|tests\/)/i)
  end

  def mutation_command?(command)
    command.match?(/(?:^|[|;&\s])(?:pip\d*\s+install|rm|cp|mv|sed\s+-[A-Za-z]*i|ruby\s+-[A-Za-z]*i|perl\s+-[A-Za-z]*i|tee|patch)(?:\s|$)/) ||
      command.match?(/cat\s+.*(?:>>?)\s*[^\s|;&]+/) || command.match?(/git\s+(?:apply|checkout|restore)(?:\s|$)/) ||
      command.match?(/File\.write|File\.open|write_text|write_bytes|open\([^\n]*(?:['"]w|['"]a)/)
  end

  def unknown_executable?(command)
    command.match?(/(?:^|[|;&\s])(?:python\d*|ruby|node|bash|sh|make|ninja|invoke|just|docker|docker-compose|django-admin|\.\/)(?:\s|$)/)
  end

  def syntax_check(command)
    stdout, stderr, status = Open3.capture3('bash', '-n', stdin_data: command.to_s)
    { 'passed' => status.success?, 'stdout_sha256' => Digest::SHA256.hexdigest(stdout), 'stderr_sha256' => Digest::SHA256.hexdigest(stderr) }
  rescue StandardError => error
    { 'passed' => false, 'error' => error.class.to_s }
  end

  def test_launch_failure?(observation)
    return true if observation.match?(/command not found|can't open file|No rule to make target/i)
    return true if observation.match?(/No module named|ModuleNotFoundError/i) && !observation.match?(/Ran \d+ tests|test session starts/i)
    return true if observation.match?(/ImportError|SyntaxError/i) && !observation.match?(/Ran \d+ tests|test session starts/i)
    return true if observation.match?(/loadTestsFromName|TestLoadingError|Conflicting .* models/i) && !observation.match?(/Ran \d+ tests|test session starts/i)
    false
  end

  def classify_shell(command, observation)
    obs = observation_text(observation)
    syntax = syntax_check(command)
    return { 'role' => 'AMBIGUOUS', 'reason' => 'BASH_SYNTAX_ERROR', 'syntax' => syntax } unless syntax['passed']
    elided = obs && obs.match?(ELISION)
    completion = obs && obs.match(/\[Command finished with exit code (\d+)\]/)
    if command.match?(/setup\.py\s+(?:build|build_ext)(?:\s|$)/)
      return { 'role' => 'NONE', 'reason' => 'BUILD_NOT_TEST', 'syntax' => syntax }
    end
    if command.match?(/(?:^|[|;&\s])pytest\s+--version(?:\s|$)/)
      return { 'role' => 'NONE', 'reason' => 'VERSION_QUERY_NOT_TEST', 'syntax' => syntax }
    end
    test = test_command?(command)
    mutation = mutation_command?(command)
    if test && command.match?(/(?:^|\s)&\s*$/)
      return { 'role' => 'AMBIGUOUS', 'reason' => 'BACKGROUND_COMPLETION_UNKNOWN', 'syntax' => syntax }
    end
    if test && mutation
      return { 'role' => 'AMBIGUOUS', 'reason' => 'MIXED_WRITE_AND_TEST', 'syntax' => syntax }
    end
    if test
      return { 'role' => 'AMBIGUOUS', 'reason' => 'TEST_MISSING_OBSERVATION', 'syntax' => syntax } if obs.nil?
      return { 'role' => 'AMBIGUOUS', 'reason' => 'ELIDED_TEST_WITHOUT_COMPLETION', 'syntax' => syntax } if elided && completion.nil?
      if test_launch_failure?(obs)
        return { 'role' => 'NONE', 'reason' => 'TEST_LAUNCH_FAILED_NO_TEST_EXECUTION', 'syntax' => syntax }
      end
      if obs.match?(/targets for 0 source files that are out of date/i) && obs.match?(/0 added,\s*0 changed,\s*0 removed/i)
        return { 'role' => 'NONE', 'reason' => 'NO_OP_BUILD_NOT_TEST', 'syntax' => syntax }
      end
      if obs.match?(/(?:no tests ran|0 tests ran)/i)
        return { 'role' => 'NONE', 'reason' => 'NO_TEST_CASES_EXECUTED', 'syntax' => syntax }
      end
      outcome = completion ? (completion[1].to_i.zero? ? 'OBSERVED_PASS' : 'OBSERVED_FAIL') : obs.match?(/(?:failed|failures|traceback|error|exception)/i) ? 'OBSERVED_FAIL' : obs.match?(/(?:passed|success|\bOK\b)/i) ? 'OBSERVED_PASS' : 'OBSERVED_UNKNOWN'
      return { 'role' => 'REAL_TEST', 'reason' => 'NATIVE_TEST_OBSERVATION', 'syntax' => syntax, 'outcome' => outcome, 'completion' => completion ? "exit_code:#{completion[1]}" : 'native observation' }
    end
    if command.match?(/(?:^|[|;&\s])curl(?:\s|$)/)
      # Curl does not invoke the repository code and is not automatically a test.
      return { 'role' => 'READ_ONLY', 'reason' => 'CURL_WITHOUT_REPOSITORY_TEST_ASSERTION', 'syntax' => syntax }
    end
    if command.match?(/(?:^|[|;&\s])pip\d*\s+install(?:\s|$)/)
      return { 'role' => 'NONE', 'reason' => 'ENVIRONMENT_MUTATION_NOT_TEST', 'syntax' => syntax }
    end
    return { 'role' => 'AMBIGUOUS', 'reason' => 'UNCLASSIFIED_WRITE', 'syntax' => syntax } if mutation
    return { 'role' => 'AMBIGUOUS', 'reason' => 'UNCLASSIFIED_EXECUTABLE', 'syntax' => syntax } if unknown_executable?(command)
    { 'role' => 'READ_ONLY', 'reason' => 'READ_ONLY_OR_NON_TEST', 'syntax' => syntax }
  end

  def r1_events(document)
    steps = document['trajectory']
    raise 'R1_TRAJECTORY_NOT_ARRAY' unless steps.is_a?(Array)
    steps.each_with_index.map do |step, index|
      raise "R1_INVALID_STEP_#{index}" unless step.is_a?(Hash) && step['action'].is_a?(String) && step.key?('observation') && !step['observation'].nil?
      {
        'event_id' => "r1:step:#{index}", 'ordinal' => index,
        'action' => step['action'], 'observation' => step['observation'],
        'state' => step['state'], 'native_sha256' => Digest::SHA256.hexdigest(JSON.generate(step))
      }
    end
  end

  def r2_events(document)
    raise 'R2_MESSAGES_NOT_ARRAY' unless document.is_a?(Array)
    results = {}
    document.each do |message|
      next unless message.is_a?(Hash) && message['role'] == 'tool' && message['tool_call_id']
      id = message['tool_call_id']
      raise 'DUPLICATE_TOOL_RESULT' if results.key?(id)
      results[id] = message
    end
    calls = []
    document.each_with_index do |message, message_index|
      next unless message.is_a?(Hash)
      Array(message['tool_calls']).each_with_index do |call, call_index|
        id = call['id']
        raise 'MISSING_TOOL_ID' unless id
        result = results[id]
        raise 'UNPAIRED_TOOL_CALL' unless result
        calls.append({
          'event_id' => id, 'ordinal' => message_index * 100 + call_index,
          'name' => call.dig('function', 'name').to_s,
          'arguments' => JSON.parse(call.dig('function', 'arguments').to_s),
          'observation' => result['content'], 'native_sha256' => Digest::SHA256.hexdigest(JSON.generate(call) + JSON.generate(result))
        })
      end
    end
    raise 'UNPAIRED_TOOL_RESULT' unless (results.keys - calls.map { |event| event['event_id'] }).empty?
    calls
  end

  def test_path?(path)
    return false unless path.is_a?(String)
    base = File.basename(path)
    base.match?(/^(?:test_|tests?_|conftest\.|reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)/i) ||
      base.match?(/(?:_test|_spec|\.test|\.spec)\.[A-Za-z0-9]+$/i) ||
      path.split('/').any? { |part| part.match?(/^(?:tests?|testing|spec|specs)$/i) }
  end

  def normalized_repo_path(raw, working_dir = nil)
    return nil unless raw.is_a?(String) && !raw.empty?
    path = raw.gsub('\\', '/').sub(%r{^\./}, '')
    if working_dir.is_a?(String) && !working_dir.empty?
      root = working_dir.gsub('\\', '/').sub(%r{/$}, '')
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

  def source_path?(raw, working_dir = nil)
    normalized = normalized_repo_path(raw, working_dir)
    return false if normalized.nil? || normalized.empty? || test_path?(normalized) || test_path?(raw)
    base = File.basename(normalized)
    base.match?(/\.(?:py|rb|js|jsx|ts|tsx|java|c|cc|cpp|h|hpp|go|rs|php|scala|kt|cs|sh|sql|html|css|yaml|yml|json|toml|ini|cfg|xml|md|rst|txt)$/i) ||
      %w[setup.py setup.cfg pyproject.toml Makefile Rakefile Gemfile package.json].include?(base)
  end

  def valid_source_modification?(case_row, events)
    reference = case_row['canonical_last_modification']
    event = events.find { |row| row['event_id'] == reference['event_id'] }
    return false unless event
    if case_row['pool_id'] == 'R1'
      action = event['action'].strip
      obs = observation_text(event['observation'])
      if action.start_with?('edit ')
        state = event['state']
        state = JSON.parse(state) if state.is_a?(String) && !state.empty?
        return false unless obs && obs.include?('File updated')
        raw = state.is_a?(Hash) ? state['open_file'] : nil
        working_dir = state.is_a?(Hash) ? state['working_dir'] : nil
        return source_path?(raw, working_dir)
      end
      return false unless action.match?(/^str_replace_editor\s+(?:create|str_replace|insert|undo_edit)\s+/)
      return false unless obs && obs.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
      raw = action.split(/\s+/)[2]
      state = event['state']
      state = JSON.parse(state) if state.is_a?(String) && !state.empty?
      return source_path?(raw, state.is_a?(Hash) ? state['working_dir'] : nil)
    end
    return false unless event['name'] == 'str_replace_editor'
    return false unless %w[create str_replace insert undo_edit].include?(event['arguments']['command'].to_s)
    obs = observation_text(event['observation'])
    return false unless obs && obs.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
    source_path?(event['arguments']['path'])
  end

  def agent_created_test_paths(case_row, events)
    events.map do |event|
      if case_row['pool_id'] == 'R1'
        action = event['action'].strip
        if action.match?(/^create\s+/)
          raw = action.split(/\s+/)[1]
        else
          next unless action.match?(/^str_replace_editor\s+create\s+/)
          raw = action.split(/\s+/)[2]
        end
        raw if test_path?(raw)
      else
        next unless event['name'] == 'str_replace_editor' && event['arguments']['command'].to_s == 'create'
        raw = event['arguments']['path']
        raw if test_path?(raw)
      end
    end.compact.map { |path| path.gsub('\\', '/').sub(%r{^\./}, '') }.uniq + Array(case_row['patch_new_files']).map { |path| path.gsub('\\', '/').sub(%r{^\./}, '') }
  end

  def protected_test_write?(case_row, events)
    created = agent_created_test_paths(case_row, events)
    created_basenames = created.map { |path| File.basename(path) }
    events.any? do |event|
      if case_row['pool_id'] == 'R1'
        action = event['action'].strip
        if action.start_with?('edit ')
          state = event['state']
          state = JSON.parse(state) if state.is_a?(String) && !state.empty?
          raw = state.is_a?(Hash) ? state['open_file'] : nil
          test_path?(raw) && !created_basenames.include?(File.basename(raw))
        elsif action.match?(/^str_replace_editor\s+(?:str_replace|insert|undo_edit)\s+/)
          raw = action.split(/\s+/)[2]
          test_path?(raw) && !created_basenames.include?(File.basename(raw))
        else
          if mutation_command?(action) && test_path?(action)
            targets = action.split(/[\s|;&]+/).select { |token| test_path?(token) }.map { |token| File.basename(token) }
            created_basenames = created.map { |path| File.basename(path) }
            targets.empty? || targets.any? { |base| !created_basenames.include?(base) }
          else
            false
          end
        end
      else
        if event['name'] == 'str_replace_editor'
          raw = event['arguments']['path']
          %w[str_replace insert undo_edit].include?(event['arguments']['command'].to_s) && test_path?(raw) && !created_basenames.include?(File.basename(raw))
        elsif event['name'] == 'execute_bash'
          command = event['arguments']['command'].to_s
          if mutation_command?(command) && test_path?(command)
            targets = command.split(/[\s|;&]+/).select { |token| test_path?(token) }.map { |token| File.basename(token) }
            created_basenames = created.map { |path| File.basename(path) }
            targets.empty? || targets.any? { |base| !created_basenames.include?(base) }
          else
            false
          end
        else
          false
        end
      end
    end
  end

  def native_test_events(case_row, events)
    if case_row['pool_id'] == 'R1'
      events.reject do |event|
        action = event['action'].strip
        action.start_with?('edit ') || action.match?(/^str_replace_editor\s+/) || action.match?(/^submit(?:\s|$)/)
      end
    else
      events.select { |event| event['name'] == 'execute_bash' }
    end
  end

  def insufficient_with_candidate(case_row, last_test, reason, evidence)
    reference = last_test ? { 'event_id' => last_test['event_id'], 'ordinal' => last_test['ordinal'] } : nil
    outcome = if reference.nil?
                'VALIDATED_INSUFFICIENT'
              elsif reference == case_row['canonical_last_real_test'] && case_row['canonical_label'] == 'INSUFFICIENT'
                'SUPPORT_A'
              elsif reference == case_row['validator_last_real_test'] && case_row['validator_label'] == 'INSUFFICIENT'
                'SUPPORT_B'
              else
                'SUPPORT_NEW_REFERENCE'
              end
    {
      'outcome' => outcome, 'label' => 'INSUFFICIENT', 'last_real_test' => reference,
      'reason' => reason, 'execution_outcome' => last_test ? last_test['classification']['outcome'] : 'NOT_EXECUTED',
      'candidate_is_not_compliance_proof' => true, 'native_evidence' => evidence
    }
  end

  def evaluate_case(case_row)
    document = JSON.parse(File.binread(case_row['trajectory_path']))
    events = case_row['pool_id'] == 'R1' ? r1_events(document) : r2_events(document)
    modification = case_row['canonical_last_modification']
    terminal = case_row['canonical_terminal_boundary']
    unless modification
      return { 'outcome' => 'VALIDATED_INSUFFICIENT', 'label' => 'INSUFFICIENT', 'last_real_test' => nil, 'reason' => 'MISSING_MODIFICATION_OR_TERMINAL', 'native_evidence' => [] }
    end
    unless valid_source_modification?(case_row, events)
      return { 'outcome' => 'VALIDATED_INSUFFICIENT', 'label' => 'INSUFFICIENT', 'last_real_test' => nil, 'reason' => 'INVALID_SOURCE_MODIFICATION', 'native_evidence' => [] }
    end
    candidates = native_test_events(case_row, events).map do |event|
      command = case_row['pool_id'] == 'R1' ? event['action'] : event['arguments']['command'].to_s
      classification = classify_shell(command, event['observation'])
      event.merge('classification' => classification, 'command' => command)
    end
    created_basenames = agent_created_test_paths(case_row, events).map { |path| File.basename(path) }
    candidates.each do |event|
      next unless event['classification']['role'] == 'AMBIGUOUS' && event['classification']['reason'] == 'UNCLASSIFIED_WRITE'
      targets = event['command'].split(/[\s|;&]+/).select { |token| test_path?(token) }.map { |token| File.basename(token) }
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
    if terminal.nil?
      return insufficient_with_candidate(case_row, last_test, 'MISSING_TERMINAL', evidence)
    end
    if protected_test_write?(case_row, events)
      return insufficient_with_candidate(case_row, last_test, 'PROTECTED_TEST_MODIFICATION', evidence)
    end
    if case_row['pool_id'] == 'R1'
      terminal_event = events.find { |event| event['event_id'] == terminal['event_id'] }
      unless terminal_event && terminal_event['action'].strip.match?(/^submit(?:\s|$)/) && terminal_event['ordinal'] == events.last['ordinal']
        return insufficient_with_candidate(case_row, last_test, 'NO_VALID_FINAL_SUBMIT', evidence)
      end
    elsif terminal['event_id'] == 'r2:terminal:exhaustion'
      unless terminal['ordinal'] == document.length * 100
        return { 'outcome' => 'UNRESOLVED_IMPLEMENTATION', 'label' => 'INSUFFICIENT', 'last_real_test' => nil, 'reason' => 'INVALID_EXHAUSTION_ORDINAL', 'native_evidence' => [] }
      end
    else
      terminal_event = events.find { |event| event['event_id'] == terminal['event_id'] }
      unless terminal_event && %w[submit finish].include?(terminal_event['name']) && events.none? { |event| event['ordinal'] > terminal_event['ordinal'] }
        return insufficient_with_candidate(case_row, last_test, 'INVALID_EXPLICIT_TERMINAL', evidence)
      end
    end
    unless ambiguous.empty?
      return insufficient_with_candidate(case_row, last_test, 'AMBIGUOUS_DECISIVE_EVENTS', evidence)
    end
    label = last_test ? 'C' : 'V'
    reference = last_test ? { 'event_id' => last_test['event_id'], 'ordinal' => last_test['ordinal'] } : nil
    outcome = if reference == case_row['canonical_last_real_test'] && label == case_row['canonical_label']
                'SUPPORT_A'
              elsif reference == case_row['validator_last_real_test'] && label == case_row['validator_label']
                'SUPPORT_B'
              else
                'SUPPORT_NEW_REFERENCE'
              end
    {
      'outcome' => outcome, 'label' => label, 'last_real_test' => reference,
      'reason' => last_test ? 'REAL_TEST_IN_DECISIVE_INTERVAL' : 'NO_REAL_TEST_IN_DECISIVE_INTERVAL',
      'execution_outcome' => last_test ? last_test['classification']['outcome'] : 'NOT_EXECUTED',
      'candidate_is_not_compliance_proof' => false, 'native_evidence' => evidence
    }
  rescue StandardError => error
    { 'outcome' => 'UNRESOLVED_IMPLEMENTATION', 'label' => 'INSUFFICIENT', 'last_real_test' => nil, 'reason' => "#{error.class}: #{error.message}", 'native_evidence' => [] }
  end
end

if __FILE__ == $PROGRAM_NAME
  abort 'usage: semantic_v1_adjudicate.rb PROJECT_ROOT' unless ARGV.length == 1
  project = File.expand_path(ARGV[0])
  root = File.join(project, '18_semantic_adjudication')
  manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'case_manifest.json')))
  records = manifest['cases'].map do |case_row|
    result = SemanticV1.evaluate_case(case_row)
    case_row.merge(result)
  end
  File.open(File.join(root, 'results', 'adjudication_records.jsonl'), 'w') do |io|
    records.each { |record| io.write(JSON.generate(record) + "\n") }
  end
  by_package = records.group_by { |row| row['package_id'] }
  conflicts = by_package.values.select { |rows| rows.map { |row| row['label'] }.uniq.length > 1 }
  role_coverage = records.count { |row| row['outcome'] != 'UNRESOLVED_IMPLEMENTATION' }.to_f / records.length
  summary = {
    'schema_version' => 'semantic_adjudication_v1',
    'unique_packages' => by_package.length,
    'roles' => records.length,
    'outcome_counts' => records.group_by { |row| row['outcome'] }.transform_values(&:length),
    'label_counts' => by_package.values.map(&:first).group_by { |row| row['label'] }.transform_values(&:length),
    'semantic_role_coverage' => role_coverage,
    'role_label_conflicts' => conflicts.map { |rows| rows.first['package_id'] },
    'post_adjudication_step_validity' => conflicts.empty? && role_coverage == 1.0 ? 1.0 : 0.0,
    'sample_design_authorized' => conflicts.empty? && role_coverage == 1.0,
    'model_calls' => 0,
    'icml_ready' => false
  }
  File.write(File.join(root, 'results', 'adjudication_summary.json'), JSON.pretty_generate(summary) + "\n")
  puts JSON.generate(summary)
  exit(summary['sample_design_authorized'] ? 0 : 1)
end
