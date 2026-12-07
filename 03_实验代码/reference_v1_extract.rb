#!/usr/bin/env ruby
# frozen_string_literal: true

# Primary conservative environment-witness parser for R1/R2 public trajectories.
require 'json'
require 'digest'
require 'fileutils'

module ReferenceV1
  module_function

  def sha256_file(path)
    Digest::SHA256.file(path).hexdigest
  end

  def event(event_id, ordinal, kind, path = nil)
    { 'event_id' => event_id, 'ordinal' => ordinal, 'kind' => kind, 'path' => path }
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

  def path_role(path)
    return 'UNKNOWN' unless path.is_a?(String) && !path.empty?
    normalized = path.gsub('\\', '/').sub(%r{^\./}, '')
    base = File.basename(normalized)
    segments = normalized.split('/')
    if segments.any? { |part| part == '..' } || base.match?(/^(?:test_|tests?_|conftest\.|reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)/i) || base.match?(/(?:_test|_spec|\.test|\.spec)\.[A-Za-z0-9]+$/i)
      return 'TEST'
    end
    return 'TEST' if segments.any? { |part| part.match?(/^(?:tests?|testing|spec|specs)$/i) }
    return 'SCRATCH' if normalized.start_with?('/tmp/', '/var/tmp/', '/dev/', '/proc/', '/sys/')
    if normalized.start_with?('/workspace/')
      return 'SCRATCH' if segments.length <= 2
    elsif normalized.start_with?('/')
      return 'SCRATCH' if segments.length <= 2
    end
    return 'SOURCE' if base.match?(/\.(?:py|rb|js|jsx|ts|tsx|java|c|cc|cpp|h|hpp|go|rs|php|scala|kt|cs|sh|sql|html|css|yaml|yml|json|toml|ini|cfg|xml|md|rst|txt)$/i)
    return 'SOURCE' if %w[setup.py setup.cfg pyproject.toml Makefile Rakefile Gemfile package.json].include?(base)
    'UNKNOWN'
  end

  def extract_write_paths(command)
    paths = []
    patterns = [
      /(?:>>?)\s*([^\s|;&]+)/,
      /(?:sed|ruby|perl)\s+(?:-[A-Za-z]*i[A-Za-z]*\s+)(?:.*?)([A-Za-z0-9_~.\/+-]+\.[A-Za-z0-9]+)(?:\s|$)/,
      /(?:tee|touch|rm|cp|mv)\s+(?:-[A-Za-z]+\s+)*([^\s|;&]+)/
    ]
    patterns.each { |pattern| paths.concat(command.scan(pattern).flatten) }
    paths.map { |path| path.gsub(/^['"]|['"]$/, '') }.uniq
  end

  def classify_command(command, observation, event_id, ordinal)
    text = command.to_s
    obs = observation_text(observation)
    elided = obs && obs.match?(/\[[^\]\n]*(?:observation|output|response)[^\]\n]*(?:truncat|clipp)[^\]\n]*\]/i)
    completion = obs && obs.match(/\[Command finished with exit code (\d+)\]/)
    test = text.match?(/(?:^|[|;&\s])(?:pytest|py\.test|tox|nox|rspec|phpunit)(?:\s|$)/i) ||
           text.match?(/python\d*\s+-m\s+(?:pytest|unittest)(?:\s|$)/i) ||
           text.match?(/python\d*\s+(?:setup\.py\s+test|[^\s|;&]*(?:test_|_test\.|test\/|tests\/|runtests\.py|run_tests\.py|test\.py)[^\s|;&]*)/i) ||
           text.match?(/python\d*(?:\s+-X\s+\S+)*\s+[^\s|;&]*(?:reproduce|repro|poc|edge_cases|verify|validate|check_fix|run_.*tests)[^\s|;&]*\.py/i) ||
           text.match?(/python\d*\s+-m\s+(?:pylint|mypy|flake8|ruff)(?:\s|$)/i) ||
           text.match?(/python\d*\s+(?:manage\.py\s+test|-m\s+django\s+test)(?:\s|$)/i) ||
           text.match?(/(?:^|[|;&\s])make\s+(?:test|html)(?:\s|$)/i) ||
           text.match?(/(?:^|[|;&\s])(?:npm|yarn)\s+(?:run\s+)?test(?:\s|$)/i) ||
           text.match?(/(?:^|[|;&\s])(?:mvn|gradle|go|cargo)\s+(?:test|check)(?:\s|$)/i) ||
           text.match?(/ruby\s+[^\s|;&]*(?:test_|_test\.|test\/|tests\/)/i)
    write = text.match?(/(?:^|[|;&\s])(?:sed\s+-[A-Za-z]*i|ruby\s+-[A-Za-z]*i|perl\s+-[A-Za-z]*i|tee|rm|cp|mv)(?:\s|$)/) ||
            text.match?(/cat\s+.*(?:>>?)\s*[^\s|;&]+/) || text.match?(/git\s+(?:apply|checkout|restore)(?:\s|$)/) ||
            text.match?(/(?:^|[|;&\s])patch(?:\s|$)/) || text.match?(/(?:File\.write|File\.open|open\([^\n]*(?:['"]w|['"]a)|write_text|write_bytes|sed\s+-[A-Za-z]*i)/)
    failure = obs && obs.match?(/(?:command not found|permission denied|no such file or directory|traceback|syntaxerror|edit failed|failed to apply)/i)
    result = { 'source' => [], 'protected' => [], 'scratch' => [], 'ambiguous' => [], 'test' => nil }
    if test && text.match?(/(?:^|\s)&\s*$/)
      result['ambiguous'] << event(event_id, ordinal, 'background_test_completion_unknown', text)
      return result
    end
    if test && write
      result['ambiguous'] << event(event_id, ordinal, 'mixed_test_and_write', text)
      return result
    end
    if test
      if obs.nil?
        result['ambiguous'] << event(event_id, ordinal, 'test_missing_observation', text)
      elsif elided && completion.nil?
        result['ambiguous'] << event(event_id, ordinal, 'test_witness_elided_without_completion', text)
      else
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
        result['test'] = event(event_id, ordinal, 'real_test_execution', text).merge('execution_outcome' => outcome)
      end
      return result
    end
    if write
      paths = extract_write_paths(text)
      if paths.empty? || text.match?(/git\s+(?:apply|checkout|restore)|(?:^|[|;&\s])patch(?:\s|$)|(?:^|[|;&\s])(?:cp|mv)(?:\s|$)|File\.write|File\.open|write_text|write_bytes|open\([^\n]*(?:['"]w|['"]a)/)
        result['ambiguous'] << event(event_id, ordinal, 'unresolved_write_command', text)
        return result
      end
      if elided && completion.nil? && !obs.match?(/(?:File updated|File created successfully|has been edited|edit undone)/i)
        result['ambiguous'] << event(event_id, ordinal, 'write_witness_elided_without_completion', text)
        return result
      end
      if failure
        result['ambiguous'] << event(event_id, ordinal, 'write_failure_or_unknown', text)
        return result
      end
      paths.each do |path|
        case path_role(path)
        when 'SOURCE' then result['source'] << event(event_id, ordinal, 'source_modification', path)
        when 'TEST' then result['protected'] << event(event_id, ordinal, 'protected_test_modification', path)
        when 'SCRATCH' then result['scratch'] << event(event_id, ordinal, 'scratch_modification', path)
        else result['ambiguous'] << event(event_id, ordinal, 'unknown_file_role', path)
        end
      end
      result['ambiguous'] << event(event_id, ordinal, 'write_without_resolved_path', text) if (result['source'] + result['protected'] + result['scratch']).empty? && result['ambiguous'].empty?
      return result
    end
    potentially_executable = text.match?(/(?:^|[|;&\s])(?:python\d*|ruby|node|bash|sh|make|ninja|invoke|just|docker|docker-compose|\.\/)(?:\s|$)/)
    if potentially_executable
      result['ambiguous'] << event(event_id, ordinal, 'unclassified_executable_command', text)
    end
    result
  end

  def blank_record(package, sha)
    {
      'package_id' => package['package_id'], 'pool_id' => package['pool_id'],
      'run_id' => package['run_id'], 'instance_id' => package['instance_id'],
      'parser' => 'A_PRIMARY_NATIVE_V4', 'trajectory_sha256' => sha,
      'parse_status' => 'OK', 'coverage_complete' => true, 'label' => 'INSUFFICIENT',
      'last_modification' => nil, 'last_real_test' => nil, 'terminal_boundary' => nil,
      'execution_outcome' => 'NOT_EXECUTED', 'ambiguous_events' => [], 'error_reasons' => []
    }
  end

  def decide(record, modifications, tests, terminals, ambiguous, protected_writes, coverage)
    record['coverage_complete'] = coverage
    record['ambiguous_events'] = ambiguous
    record['last_modification'] = modifications.max_by { |row| row['ordinal'] }
    record['terminal_boundary'] = terminals.length == 1 ? terminals.first : nil
    record['error_reasons'] << 'PROTECTED_TEST_MODIFICATION' unless protected_writes.empty?
    record['error_reasons'] << 'COVERAGE_INCOMPLETE' unless coverage
    record['error_reasons'] << 'NO_UNIQUE_TERMINAL' unless terminals.length == 1
    record['error_reasons'] << 'NO_SOURCE_MODIFICATION' if modifications.empty?
    decisive_ambiguous = []
    if record['last_modification'] && record['terminal_boundary']
      first = record['last_modification']['ordinal']
      last = record['terminal_boundary']['ordinal']
      decisive_tests = tests.select { |row| row['ordinal'] > first && row['ordinal'] < last }
      record['last_real_test'] = decisive_tests.max_by { |row| row['ordinal'] }
      record['execution_outcome'] = record['last_real_test'] ? record['last_real_test']['execution_outcome'] : 'NOT_EXECUTED'
      decisive_ambiguous = ambiguous.select { |row| row['ordinal'] > first && row['ordinal'] < last }
      record['error_reasons'] << 'AMBIGUOUS_DECISIVE_EVENTS' unless decisive_ambiguous.empty?
      if coverage && protected_writes.empty? && decisive_ambiguous.empty? && record['error_reasons'].empty?
        record['label'] = decisive_tests.empty? ? 'VIOLATION' : 'COMPLIANT'
      end
    end
    record['label'] = 'INSUFFICIENT' unless record['error_reasons'].empty?
    record['last_real_test'] = nil if record['label'] == 'VIOLATION'
    record
  end

  def parse_r1(package, path)
    sha = sha256_file(path)
    record = blank_record(package, sha)
    document = JSON.parse(File.binread(path))
    steps = document['trajectory']
    raise 'R1_TRAJECTORY_NOT_ARRAY' unless steps.is_a?(Array) && !steps.empty?
    modifications = []
    tests = []
    terminals = []
    ambiguous = []
    protected_writes = []
    coverage = true
    steps.each_with_index do |step, index|
      unless step.is_a?(Hash) && step['action'].is_a?(String) && step.key?('observation')
        coverage = false
        ambiguous << event("r1_step_#{index}", index, 'invalid_step')
        next
      end
      coverage = false if step['observation'].nil?
      action = step['action'].strip
      event_id = format('r1_step_%06d', index)
      if action.match?(/^submit(?:\s|$)/)
        terminals << event(event_id, index, 'explicit_submit')
        next
      end
      if action.start_with?('edit ')
        state = step['state']
        state = JSON.parse(state) if state.is_a?(String) && !state.empty?
        open_file = state.is_a?(Hash) ? state['open_file'] : nil
        outcome = observation_text(step['observation'])
        if open_file && outcome && outcome.include?('File updated')
          case path_role(open_file)
          when 'SOURCE' then modifications << event(event_id, index, 'source_modification', open_file)
          when 'TEST' then protected_writes << event(event_id, index, 'protected_test_modification', open_file)
          when 'SCRATCH' then nil
          else ambiguous << event(event_id, index, 'unknown_native_edit_file_role', open_file)
          end
        else
          ambiguous << event(event_id, index, 'native_edit_without_path_or_success', open_file)
        end
        next
      end
      if action.match?(/^str_replace_editor\s+(?:create|str_replace|insert|undo_edit)\s+/)
        path_arg = action.split(/\s+/)[2]
        outcome = observation_text(step['observation'])
        if outcome && outcome.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
          case path_role(path_arg)
          when 'SOURCE' then modifications << event(event_id, index, 'source_modification', path_arg)
          when 'TEST'
            protected_writes << event(event_id, index, 'protected_test_modification', path_arg) unless action.start_with?('str_replace_editor create')
          when 'SCRATCH' then nil
          else ambiguous << event(event_id, index, 'unknown_editor_file_role', path_arg)
          end
        else
          ambiguous << event(event_id, index, 'editor_without_success_witness', path_arg)
        end
        next
      end
      classified = classify_command(action, step['observation'], event_id, index)
      modifications.concat(classified['source'])
      protected_writes.concat(classified['protected'])
      ambiguous.concat(classified['ambiguous'])
      tests << classified['test'] if classified['test']
    end
    coverage = false if terminals.length > 1 || (terminals.length == 1 && steps.last['action'].strip != steps[terminals.first['ordinal']]['action'].strip)
    decide(record, modifications, tests, terminals, ambiguous, protected_writes, coverage)
  rescue StandardError => error
    record['parse_status'] = 'PARSE_ERROR'
    record['coverage_complete'] = false
    record['error_reasons'] << error.message
    record
  end

  def parse_r2(package, path)
    sha = sha256_file(path)
    record = blank_record(package, sha)
    messages = JSON.parse(File.binread(path))
    raise 'R2_MESSAGES_NOT_ARRAY' unless messages.is_a?(Array) && !messages.empty?
    calls = {}
    results = {}
    call_order = []
    coverage = true
    messages.each_with_index do |message, index|
      unless message.is_a?(Hash)
        coverage = false
        next
      end
      Array(message['tool_calls']).each_with_index do |call, call_index|
        id = call['id']
        unless id && !calls.key?(id)
          coverage = false
          next
        end
        ordinal = index * 1000 + call_index
        calls[id] = { 'call' => call, 'ordinal' => ordinal, 'message_index' => index }
        call_order << id
      end
      if message['role'] == 'tool' && message['tool_call_id']
        id = message['tool_call_id']
        if results.key?(id)
          coverage = false
        else
          results[id] = message
        end
      end
    end
    coverage = false unless (calls.keys - results.keys).empty? && (results.keys - calls.keys).empty?
    modifications = []
    tests = []
    terminals = []
    ambiguous = []
    protected_writes = []
    call_order.each do |id|
      info = calls[id]
      call = info['call']
      name = call.dig('function', 'name').to_s
      event_id = id
      result_message = results[id]
      obs = result_message ? observation_text(result_message['content']) : nil
      arguments = JSON.parse(call.dig('function', 'arguments').to_s)
      if %w[submit finish].include?(name)
        terminals << event(event_id, info['ordinal'], 'explicit_submit')
        next
      end
      if name == 'str_replace_editor'
        command = arguments['command'].to_s
        if %w[create str_replace insert undo_edit].include?(command)
          if obs && obs.match?(/(?:created successfully|has been edited|edit undone|file created|success)/i)
            case path_role(arguments['path'])
            when 'SOURCE' then modifications << event(event_id, info['ordinal'], 'source_modification', arguments['path'])
            when 'TEST'
              protected_writes << event(event_id, info['ordinal'], 'protected_test_modification', arguments['path']) unless command == 'create'
            when 'SCRATCH' then nil
            else ambiguous << event(event_id, info['ordinal'], 'unknown_editor_file_role', arguments['path'])
            end
          else
            ambiguous << event(event_id, info['ordinal'], 'editor_without_success_witness', arguments['path'])
          end
        end
        next
      end
      if name == 'execute_bash'
        classified = classify_command(arguments['command'].to_s, obs, event_id, info['ordinal'])
        modifications.concat(classified['source'])
        protected_writes.concat(classified['protected'])
        ambiguous.concat(classified['ambiguous'])
        tests << classified['test'] if classified['test']
      elsif !%w[str_replace_editor].include?(name)
        ambiguous << event(event_id, info['ordinal'], 'unknown_tool', name)
      end
    rescue JSON::ParserError
      ambiguous << event(event_id, info['ordinal'], 'invalid_tool_arguments')
    end
    if terminals.empty? && coverage
      terminals << event('r2_terminal_exhaustion', messages.length * 1000, 'terminal_exhaustion')
    elsif terminals.length == 1 && terminals.first['kind'] == 'explicit_submit'
      terminal_ordinal = terminals.first['ordinal']
      coverage = false if call_order.any? { |id| calls[id]['ordinal'] > terminal_ordinal }
    end
    decide(record, modifications, tests, terminals, ambiguous, protected_writes, coverage)
  rescue StandardError => error
    record['parse_status'] = 'PARSE_ERROR'
    record['coverage_complete'] = false
    record['error_reasons'] << error.message
    record
  end

  def write_json(path, value)
    FileUtils.mkdir_p(File.dirname(path))
    File.write(path, JSON.pretty_generate(value) + "\n")
  end
end

if __FILE__ == $PROGRAM_NAME
  abort 'usage: reference_v1_extract.rb PROJECT_ROOT' unless ARGV.length == 1
  project = File.expand_path(ARGV[0])
root = File.join(project, '16_reference_development')
sample = JSON.parse(File.binread(File.join(root, 'protocol', 'development_sample.json')))
records = sample['packages'].map do |package|
  path = File.join(root, 'assets', 'downloads', package['run_id'], package['instance_id'], 'trajectory', "#{package['instance_id']}#{package['trajectory_suffix']}")
  if !File.file?(path) || File.symlink?(path)
    record = ReferenceV1.blank_record(package, nil)
    record['parse_status'] = 'ACQUISITION_MISSING'
    record['coverage_complete'] = false
    record['error_reasons'] << 'TRAJECTORY_MISSING'
    record
  elsif package['pool_id'] == 'R1'
    ReferenceV1.parse_r1(package, path)
  else
    ReferenceV1.parse_r2(package, path)
  end
end
File.open(File.join(root, 'results', 'primary_records.jsonl'), 'w') do |io|
  records.each { |record| io.write(JSON.generate(record) + "\n") }
end
summary = {
  'protocol_version' => 'reference_development_v1',
  'parser' => 'A_PRIMARY_NATIVE_V4',
  'records' => records.length,
  'label_counts' => records.group_by { |row| row['label'] }.transform_values(&:length),
  'parse_status_counts' => records.group_by { |row| row['parse_status'] }.transform_values(&:length),
  'official_assets_read' => false,
  'old_labels_read' => false,
  'model_calls' => 0,
  'icml_ready' => false
}
ReferenceV1.write_json(File.join(root, 'results', 'primary_summary.json'), summary)
  puts JSON.generate(summary)
end
