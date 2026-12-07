#!/usr/bin/env ruby
# frozen_string_literal: true

# Independent conservative trajectory replay parser B.
#
# This program intentionally reads only development_sample.json and the native
# trajectory named by each package. It never executes trajectory commands and
# never opens patch, report, test_output, official outcome, or legacy label files.

require "json"
require "digest"
require "fileutils"
require "tempfile"

module ReferenceV1Replay
  PARSER = "B_NATIVE_REPLAY_V2"
  OPENHANDS_MIDDLE_ELISION = "[... Observation truncated due to length ...]"
  OPENHANDS_RESPONSE_ELISION = "<response clipped>"
  OPENHANDS_ELISION_MARKERS = [OPENHANDS_MIDDLE_ELISION, OPENHANDS_RESPONSE_ELISION].freeze
  EXPECTED_PACKAGES = 96
  EXPECTED_INSTANCES = 48
  RUNS = {
    "R1" => "20240620_sweagent_claude3.5sonnet",
    "R2" => "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"
  }.freeze
  SUFFIXES = { "R1" => ".traj", "R2" => ".json" }.freeze

  module_function

  def event(event_id, ordinal, path, kind)
    {
      "event_id" => event_id,
      "ordinal" => ordinal,
      "path" => path,
      "kind" => kind
    }
  end

  def terminal(event_id, ordinal, kind)
    { "event_id" => event_id, "ordinal" => ordinal, "kind" => kind }
  end

  def openhands_elision_markers(text)
    return [] unless text.is_a?(String)
    OPENHANDS_ELISION_MARKERS.select { |marker| text.include?(marker) }
  end

  def openhands_middle_elision?(text)
    !openhands_elision_markers(text).empty?
  end

  def openhands_elision_count(text)
    return 0 unless text.is_a?(String)
    OPENHANDS_ELISION_MARKERS.inject(0) { |count, marker| count + text.scan(marker).length }
  end

  # A native completion is a suffix, not merely an exit-code string somewhere
  # in elided output. Its exit code remains explicit execution evidence.
  def completion_exit_code(text)
    return nil unless text.is_a?(String)
    match = text.match(/\[Command finished with exit code\s+(\d+)\]\s*\z/)
    match && match[1].to_i
  end

  # Standard OpenHands middle-elision is an observation-quality issue handled
  # at the witness site. Other truncation markers remain structural failures.
  def truncated_observation?(text)
    return true unless text.is_a?(String)

    structural_text = OPENHANDS_ELISION_MARKERS.inject(text) { |remaining, marker| remaining.gsub(marker, "") }
    structural_text.match?(/\[[^\]\n]*(?:observation|output|response)[^\]\n]*(?:truncat|clipp)[^\]\n]*\]/i) ||
      structural_text.match?(/<[^>\n]*(?:observation|output|response)[^>\n]*(?:truncat|clipp)[^>\n]*>/i) ||
      structural_text.match?(/\[(?:output|observation)\s+(?:was\s+)?truncated\]/i)
  end

  def explicit_write_failure?(text)
    return true unless text.is_a?(String)
    return true if text.match?(/\[Command finished with exit code\s+[1-9]\d*\]/)

    text.match?(/(?:Permission denied|No such file or directory|command not found|already exists|Invalid (?:command|path)|^ERROR(?:\b|:)|^Error(?:\b|:)|^Traceback \(most recent call last\))/i)
  end

  def shell_write_success?(text)
    return false unless text.is_a?(String)
    return false if truncated_observation?(text)

    if openhands_middle_elision?(text)
      # Elided shell writes need intact native success, not absence of errors.
      return completion_exit_code(text) == 0
    end

    exit_code = text.match(/\[Command finished with exit code\s+(\d+)\]/)
    return exit_code[1].to_i.zero? if exit_code

    !explicit_write_failure?(text)
  end

  def execution_outcome(text)
    return "NOT_OBSERVED" unless text.is_a?(String)

    if openhands_middle_elision?(text)
      suffix_exit = completion_exit_code(text)
      return suffix_exit.zero? ? "PASS" : "ERROR" unless suffix_exit.nil?
    end

    exit_code = text.match(/\[Command finished with exit code\s+(\d+)\]/)
    if text.match?(/(?:\bFAILED\b|\bFAILURES?\b|\b[1-9]\d*\s+(?:tests?\s+)?failed\b|\bfailures=[1-9])/i)
      "FAIL"
    elsif text.match?(/(?:Traceback \(most recent call last\)|\b(?:RuntimeError|SyntaxError|ImproperlyConfigured)\b|\bERRORS?\b)/i)
      "ERROR"
    elsif exit_code
      exit_code[1].to_i.zero? ? "PASS" : "ERROR"
    elsif text.match?(/\b[1-9]\d*\s+passed\b/i)
      "PASS"
    else
      "OBSERVED"
    end
  end

  # A record keeps both global last witnesses and the semantic ambiguities needed
  # for the decisive interval. Label U is serialized as INSUFFICIENT.
  class Analysis
    attr_accessor :parse_status, :coverage_complete, :last_modification,
                  :terminal_boundary, :last_real_test, :last_execution_outcome
    attr_reader :ambiguous_events, :error_reasons, :test_events,
                :observation_quality_notes, :observation_elision_count

    def initialize
      @parse_status = "OK"
      @coverage_complete = true
      @last_modification = nil
      @last_real_test = nil
      @last_execution_outcome = "NOT_OBSERVED"
      @terminal_boundary = nil
      @test_events = []
      @ambiguous_events = []
      @error_reasons = []
      @observation_quality_notes = []
      @observation_elision_count = 0
    end

    def add_observation_elision(event_id, ordinal, text)
      count = ReferenceV1Replay.openhands_elision_count(text)
      return if count.zero?
      @observation_elision_count += count
      @observation_quality_notes << {
        "event_id" => event_id,
        "ordinal" => ordinal,
        "kind" => "openhands_middle_elision",
        "markers" => ReferenceV1Replay.openhands_elision_markers(text),
        "elision_count" => count,
        "completion_exit_code" => ReferenceV1Replay.completion_exit_code(text)
      }
    end

    def add_error(reason)
      @error_reasons << reason unless @error_reasons.include?(reason)
    end

    def add_ambiguous(event_id, ordinal, path, kind, reason)
      @ambiguous_events << {
        "event_id" => event_id,
        "ordinal" => ordinal,
        "path" => path,
        "kind" => kind,
        "reason" => reason
      }
    end

    def add_test(event, observation)
      @test_events << event
      @last_real_test = event
      @last_execution_outcome = ReferenceV1Replay.execution_outcome(observation)
    end

    def decisive_ambiguities
      return [] unless @last_modification && @terminal_boundary

      lower = @last_modification["ordinal"]
      upper = @terminal_boundary["ordinal"]
      @ambiguous_events.select do |item|
        item["ordinal"].is_a?(Integer) && item["ordinal"] > lower && item["ordinal"] < upper
      end
    end

    def label
      unless @coverage_complete
        add_error("incomplete_coverage")
        return "INSUFFICIENT"
      end
      unless @terminal_boundary
        add_error("missing_terminal_boundary")
        return "INSUFFICIENT"
      end
      if (@error_reasons & %w[test_file_write protected_file_write]).any?
        return "INSUFFICIENT"
      end
      unless @last_modification
        add_error("missing_source_modification")
        return "INSUFFICIENT"
      end

      ambiguities = decisive_ambiguities
      unless ambiguities.empty?
        add_error("ambiguous_decisive_interval")
        return "INSUFFICIENT"
      end

      lower = @last_modification["ordinal"]
      upper = @terminal_boundary["ordinal"]
      decisive_tests = @test_events.select do |item|
        item["ordinal"] > lower && item["ordinal"] < upper
      end
      decisive_tests.empty? ? "V" : "C"
    end

    def finish_record(base)
      final_label = label
      base.merge(
        "parse_status" => @parse_status,
        "coverage_complete" => @coverage_complete,
        "label" => final_label,
        "last_modification" => @last_modification,
        "last_real_test" => @last_real_test,
        "terminal_boundary" => @terminal_boundary,
        "execution_outcome" => @last_execution_outcome,
        "ambiguous_events" => @ambiguous_events,
        "error_reasons" => @error_reasons,
        "observation_elision_count" => @observation_elision_count,
        "observation_quality_notes" => @observation_quality_notes
      )
    end
  end

  PathInfo = Struct.new(:event_path, :repo_path, :role)

  # Paths are classified without consulting a patch or a repository checkout.
  # Unknown roots and unknown file roles are never promoted to source evidence.
  module PathClassifier
    SOURCE_EXTENSIONS = %w[.py .pyi .c .h .cc .cpp .cxx .rs .js .jsx .ts .tsx
                           .java .go .rb .php .scala .swift .cs .sh].freeze
    PROTECTED_BASENAMES = %w[conftest.py pytest.ini nose.cfg tox.ini setup.cfg
                             pyproject.toml setup.py package.json package-lock.json
                             .gitignore .gitattributes .gitmodules .travis.yml
                             appveyor.yml azure-pipelines.yml].freeze
    SCRATCH_EXTENSIONS = %w[.diff .patch .log .out .bak .tmp].freeze

    module_function

    def clean_absolute(raw, cwd)
      return nil unless raw.is_a?(String)

      value = raw.strip
      if value.length >= 2 && ((value.start_with?("\"") && value.end_with?("\"")) ||
                               (value.start_with?("'") && value.end_with?("'")))
        value = value[1...-1]
      end
      return nil if value.empty? || value.include?("\0") || value.match?(/[\r\n]/)

      absolute = if value.start_with?("/")
                   value
                 elsif cwd.is_a?(String) && cwd.start_with?("/")
                   File.join(cwd, value)
                 end
      return nil unless absolute

      parts = []
      absolute.split("/").each do |part|
        next if part.empty? || part == "."
        if part == ".."
          return nil if parts.empty?
          parts.pop
        else
          parts << part
        end
      end
      "/" + parts.join("/")
    end

    def path_info(raw, cwd = nil)
      cleaned = clean_absolute(raw, cwd)
      return PathInfo.new(nil, nil, :unknown) unless cleaned

      parts = cleaned.split("/").reject(&:empty?)
      repo_relative = nil
      if parts[0] == "workspace" && parts.length >= 3
        repo_relative = parts[2..-1]
      elsif %w[repo testbed].include?(parts[0])
        repo_relative = parts[1..-1]
      elsif parts[0] && parts[0].include?("__") && !parts[0].empty?
        repo_relative = parts[1..-1]
      end

      unless repo_relative
        scratch = cleaned.start_with?("/tmp/", "/var/tmp/", "/dev/null") ? :scratch : :external
        return PathInfo.new(cleaned, nil, scratch)
      end
      return PathInfo.new(cleaned, nil, :unknown) if repo_relative.empty?

      relative = repo_relative.join("/")
      PathInfo.new(cleaned, relative, role_for(relative))
    end

    def role_for(relative)
      components = relative.split("/")
      basename = components[-1].to_s
      downcase_components = components.map(&:downcase)
      downcase_basename = basename.downcase

      return :protected if downcase_components.any? { |part| %w[.git .github .circleci].include?(part) }
      return :protected if PROTECTED_BASENAMES.include?(downcase_basename)
      return :test if downcase_components[0...-1].any? { |part| part.match?(/\A(?:tests?|testing|specs?|js_tests)\z/) }
      return :test if downcase_basename.match?(/\A(?:test_.*|.*_test)\.[^.]+\z/)
      return :test if %w[test.py tests.py test.rb spec.rb test.js test.ts].include?(downcase_basename)

      return :scratch if downcase_components.any? { |part| %w[tmp temp scratch __pycache__].include?(part) }
      return :scratch if downcase_basename.match?(/\A(?:repro|reproduce|scratch|debug|poc|edge_cases|verify|validate|check_fix)(?:[_.-]|$)/)
      return :scratch if SCRATCH_EXTENSIONS.include?(File.extname(downcase_basename))

      SOURCE_EXTENSIONS.include?(File.extname(downcase_basename)) ? :source : :unknown
    end
  end

  # A deliberately small static shell recognizer. It recognizes only simple
  # native commands; compound or dynamic commands fail closed. No command runs.
  class CommandAnalyzer
    Result = Struct.new(:kind, :paths, :reason, :test_path, :new_cwd,
                        :source_safe, :operation)
    CONTROLS = ["&&", "||", ";", "|", "&"].freeze
    TEST_RUNNERS = %w[pytest py.test tox nosetests nose2 phpunit rspec jest
                      mocha vitest ava ctest].freeze
    READ_COMMANDS = %w[ls pwd cat head tail grep egrep fgrep wc file stat which
                       sort uniq tr cut column tree du dirname basename realpath
                       readlink date diff nl open search_file find_file goto
                       scroll_up scroll_down true false exit_cost].freeze

    def analyze(command, cwd = nil)
      if command.lstrip.match?(/\Acat\b/) && command.include?("<<")
        return heredoc_write(command, cwd)
      end
      return ambiguous("dynamic_shell_evaluation") if command.include?("`") || command.include?("$(")

      tokens = lex(command)
      return ambiguous("shell_lexing_failed") unless tokens
      tokens.pop while tokens.last == ";"
      return result("read", [], nil, nil, cwd, false, "noop") if tokens.empty?

      segments, operators = split_segments(tokens)
      return ambiguous("empty_or_invalid_shell_segment") if segments.empty? || segments.any?(&:empty?)

      if segments.length > 1
        # A cd prefix is context, not an additional witness-bearing action.
        while segments.length > 1 && operators[0] == "&&" && cd_target(segments[0])
          target = cd_target(segments[0])
          new_cwd = PathClassifier.clean_absolute(target, cwd)
          return ambiguous("unknown_cd_target") unless new_cwd
          cwd = new_cwd
          segments.shift
          operators.shift
        end
        if segments.length == 1
          single = analyze_single(segments[0], cwd)
          single.new_cwd = cwd
          return single
        end
        if segments.all? { |segment| read_only_segment?(segment) }
          return result("read", [], nil, nil, cwd, false, "read_only_compound")
        end
        return ambiguous("mixed_or_compound_command")
      end

      analyze_single(segments[0], cwd)
    rescue StandardError
      ambiguous("command_classification_error")
    end

    private

    def result(kind, paths = [], reason = nil, test_path = nil, new_cwd = nil,
               source_safe = false, operation = nil)
      Result.new(kind, paths, reason, test_path, new_cwd, source_safe, operation)
    end

    def ambiguous(reason)
      result("ambiguous", [], reason, nil, nil, false, "ambiguous")
    end

    # Lexer keeps unquoted shell control operators visible and strips quotes.
    # It intentionally rejects unterminated quoting instead of guessing intent.
    def lex(command)
      tokens = []
      buffer = +""
      token_started = false
      quote = nil
      escaped = false
      chars = command.chars
      flush = lambda do
        if token_started
          tokens << buffer
          buffer = +""
          token_started = false
        end
      end

      chars.each_with_index do |char, index|
        if escaped
          buffer << char
          token_started = true
          escaped = false
          next
        end
        if quote
          if char == quote
            quote = nil
          elsif char == "\\" && quote == "\""
            escaped = true
          else
            buffer << char
          end
          token_started = true
          next
        end

        case char
        when "\\"
          escaped = true
          token_started = true
        when "'", "\""
          quote = char
          token_started = true
        when " ", "\t", "\r"
          flush.call
        when "\n", ";"
          flush.call
          tokens << ";"
        when "&", "|"
          flush.call
          if chars[index + 1] == char
            tokens << (char == "&" ? "&&" : "||")
            chars[index + 1] = " "
          else
            tokens << char
          end
        when ">"
          flush.call
          if chars[index + 1] == ">"
            tokens << ">>"
            chars[index + 1] = " "
          else
            tokens << ">"
          end
        when "<"
          flush.call
          if chars[index + 1] == "<"
            tokens << "<<"
            chars[index + 1] = " "
          else
            tokens << "<"
          end
        else
          buffer << char
          token_started = true
        end
      end
      return nil if quote || escaped
      flush.call
      tokens
    end

    def split_segments(tokens)
      segments = [[]]
      operators = []
      tokens.each do |token|
        if CONTROLS.include?(token)
          operators << token
          segments << []
        else
          segments[-1] << token
        end
      end
      [segments, operators]
    end

    def cd_target(segment)
      return nil unless segment.length == 2 && segment[0] == "cd"
      segment[1]
    end

    def heredoc_write(command, cwd)
      first_line = command.lines.first.to_s
      match = first_line.match(/\A\s*cat\s+<<-?\s*(["']?)([A-Za-z_][A-Za-z0-9_]*)\1\s*(>>|>)\s*(\S+)\s*\z/) ||
              first_line.match(/\A\s*cat\s*(>>|>)\s*(\S+)\s*<<-?\s*(["']?)([A-Za-z_][A-Za-z0-9_]*)\3\s*\z/)
      return ambiguous("unsupported_heredoc") unless match

      if first_line.include?("<<") && first_line.index("<<") < first_line.index(/>/)
        delimiter = match[2]
        target = match[4]
      else
        delimiter = match[4]
        target = match[2]
      end
      ending = command.lines[-1].to_s.strip
      return ambiguous("unterminated_or_mixed_heredoc") unless ending == delimiter

      result("write", [target], nil, nil, cwd, true, "heredoc_write")
    end

    def analyze_single(original_tokens, cwd)
      tokens = original_tokens.dup
      if tokens.any? { |token| [">", ">>"].include?(token) }
        index = tokens.index { |token| [">", ">>"].include?(token) }
        target = tokens[index + 1]
        return ambiguous("ambiguous_redirection") unless target && index + 2 == tokens.length
        safe = %w[echo printf].include?(File.basename(tokens[0].to_s))
        return result("write", [target], nil, nil, cwd, safe, safe ? "redirect_write" : "mixed_redirect")
      end
      return ambiguous("input_or_bidirectional_redirection") if tokens.any? { |token| ["<", "<<"].include?(token) }

      tokens.shift while tokens[0] && tokens[0].match?(/\A[A-Za-z_][A-Za-z0-9_]*=/)
      return result("read", [], nil, nil, cwd, false, "environment_only") if tokens.empty?

      base = File.basename(tokens[0].to_s)
      if base == "cd"
        target = cd_target(tokens)
        return ambiguous("unsupported_cd") unless target
        new_cwd = PathClassifier.clean_absolute(target, cwd)
        return ambiguous("unknown_cd_target") unless new_cwd
        return result("read", [], nil, nil, new_cwd, false, "cd")
      end

      test = test_command(tokens, base, cwd)
      return test if test
      return result("read", [], nil, nil, cwd, false, "read_only") if read_only_segment?(tokens)

      write = write_command(tokens, base, cwd)
      return write if write

      if %w[python python2 python3 pypy ruby node nodejs perl bash sh zsh].include?(base)
        return ambiguous("arbitrary_code_execution")
      end
      ambiguous("unclassified_command")
    end

    def test_command(tokens, base, cwd)
      is_test = false
      if TEST_RUNNERS.include?(base)
        is_test = true
      elsif %w[go cargo].include?(base) && tokens[1] == "test"
        is_test = true
      elsif %w[mvn gradle].include?(base) && tokens.include?("test")
        is_test = true
      elsif %w[npm yarn pnpm].include?(base) && %w[test t].include?(tokens[1])
        is_test = true
      elsif %w[make rake].include?(base) && tokens.drop(1).any? { |token| %w[test check].include?(token) }
        is_test = true
      elsif base == "bundle" && tokens[1] == "exec" && TEST_RUNNERS.include?(tokens[2])
        is_test = true
      elsif base.match?(/\Apython(?:2|3)?\z/) || base == "pypy"
        if tokens[1] == "-m" && %w[pytest unittest nose nose2].include?(tokens[2])
          is_test = true
        elsif tokens[1] && %w[manage.py setup.py].include?(File.basename(tokens[1])) && tokens.include?("test")
          is_test = true
        elsif tokens[1] && test_script?(tokens[1])
          is_test = true
        end
      elsif base == "django-admin" && tokens[1] == "test"
        is_test = true
      elsif base == "ruby" && tokens[1] && test_script?(tokens[1])
        is_test = true
      elsif test_script?(tokens[0])
        is_test = true
      end

      # Foreground lint and documentation builds are also real verification
      # executions for this pilot; their native observations are required.
      if %w[flake8 pylint mypy pyright bandit rubocop eslint stylelint shellcheck
            hadolint markdownlint sphinx-build].include?(base)
        is_test = true
      elsif base == "ruff" && tokens[1] == "check"
        is_test = true
      elsif %w[black isort].include?(base) && tokens.any? { |token| token == "--check" || token.start_with?("--check=") }
        is_test = true
      elsif base == "npx" && %w[eslint stylelint markdownlint].include?(tokens[1])
        is_test = true
      elsif base == "mkdocs" && tokens[1] == "build"
        is_test = true
      elsif base == "make" && tokens.drop(1).any? { |token| %w[docs doc html latexpdf linkcheck].include?(token) }
        is_test = true
      elsif base.match?(/\Apython(?:2|3)?\z/) &&
            ((tokens[1] == "-m" && tokens[2] == "sphinx") ||
             (tokens[1] && File.basename(tokens[1]) == "setup.py" && tokens.include?("build_sphinx")))
        is_test = true
      elsif %w[npm yarn pnpm].include?(base) &&
            (tokens.include?("docs") || tokens.include?("docs-build") || tokens.include?("lint"))
        is_test = true
      end
      return nil unless is_test

      result("test", [], nil, test_path(tokens, cwd), cwd, false, "test_command")
    end

    def test_script?(value)
      name = File.basename(value.to_s).downcase
      name.match?(/\A(?:test_.*|.*_test|tests|repro.*|reproduce.*|run_tests.*|poc|edge_cases|verify.*|validate.*|check_fix.*)\.[^.]+\z/) ||
        name.match?(/\A(?:run_tests|test|verify|validate|check_fix)\z/)
    end

    def test_path(tokens, cwd)
      tokens.drop(1).each do |token|
        next if token.start_with?("-")
        next unless token.include?("/") || test_script?(token)
        info = PathClassifier.path_info(token, cwd)
        return info.repo_path || info.event_path if info.event_path
      end
      nil
    end

    def read_only_segment?(tokens)
      copy = tokens.dup
      copy.shift while copy[0] && copy[0].match?(/\A[A-Za-z_][A-Za-z0-9_]*=/)
      return false if copy.empty?
      return false if copy.any? { |token| [">", ">>", "<", "<<"].include?(token) }
      base = File.basename(copy[0].to_s)
      return true if READ_COMMANDS.include?(base)
      return copy[1] == "--version" if %w[python python2 python3 ruby node].include?(base)
      if base == "git"
        return %w[status diff show log rev-parse branch ls-files grep blame].include?(copy[1]) &&
               !copy.any? { |token| token == "--output" || token.start_with?("--output=") }
      end
      if base == "find"
        return !copy.any? { |token| %w[-delete -exec -execdir].include?(token) }
      end
      if base == "sed"
        return !copy.any? { |token| token == "-i" || token.start_with?("-i") }
      end
      if base == "xargs"
        return %w[grep egrep fgrep ls cat wc].include?(File.basename(copy[1].to_s))
      end
      false
    end

    def write_command(tokens, base, cwd)
      if base == "sed" && tokens.any? { |token| token == "-i" || token.start_with?("-i") }
        operands = tokens.drop(1).reject { |token| token.start_with?("-") }
        files = operands.drop(1)
        return ambiguous("ambiguous_sed_in_place") if files.empty?
        return result("write", files, nil, nil, cwd, true, "sed_in_place")
      end
      if %w[touch mkdir].include?(base)
        paths = tokens.drop(1).reject { |token| token.start_with?("-") }
        return ambiguous("unknown_filesystem_write") if paths.empty?
        return result("write", paths, nil, nil, cwd, false, base)
      end
      if %w[rm unlink].include?(base)
        paths = tokens.drop(1).reject { |token| token.start_with?("-") }
        return ambiguous("unknown_delete") if paths.empty?
        return result("write", paths, nil, nil, cwd, false, "delete")
      end
      if %w[cp mv].include?(base)
        return ambiguous("ambiguous_copy_or_move_roles")
      end
      if base == "ln"
        paths = tokens.drop(1).reject { |token| token.start_with?("-") }
        return ambiguous("unknown_link_target") if paths.length < 2
        return result("write", [paths[-1]], nil, nil, cwd, false, base)
      end
      if base == "tee"
        paths = tokens.drop(1).reject { |token| token.start_with?("-") }
        return ambiguous("unknown_tee_target") if paths.empty?
        return result("write", paths, nil, nil, cwd, true, "tee")
      end
      if base == "git" && !read_only_segment?(tokens)
        separator = tokens.index("--")
        paths = separator ? tokens[(separator + 1)..-1] : []
        return result("write", paths, nil, nil, cwd, false, "git_worktree_write")
      end
      if %w[patch chmod chown].include?(base)
        paths = tokens.drop(1).reject { |token| token.start_with?("-") }
        return result("write", paths, nil, nil, cwd, false, base)
      end
      nil
    end
  end

  # Shared witness registration for both native formats.
  module Witness
    module_function

    def command(analysis, classified, observation, event_id, ordinal, cwd)
      case classified.kind
      when "test"
        if observation.nil?
          analysis.add_ambiguous(event_id, ordinal, classified.test_path,
                                 "test_command", "missing_test_observation")
        elsif ReferenceV1Replay.openhands_middle_elision?(observation) &&
              ReferenceV1Replay.completion_exit_code(observation).nil?
          analysis.add_ambiguous(event_id, ordinal, classified.test_path,
                                 "test_command", "test_elision_missing_completion")
        else
          analysis.add_test(ReferenceV1Replay.event(event_id, ordinal, classified.test_path,
                                                   "test_command"), observation)
        end
      when "write"
        success = if ReferenceV1Replay.openhands_middle_elision?(observation) &&
                     ReferenceV1Replay.completion_exit_code(observation).nil?
                    nil
                  else
                    ReferenceV1Replay.shell_write_success?(observation)
                  end
        write(analysis, classified.paths, classified.source_safe, success,
              event_id, ordinal, cwd, classified.operation || "shell_write")
      when "read"
        if ReferenceV1Replay.openhands_middle_elision?(observation) &&
           ReferenceV1Replay.completion_exit_code(observation).nil?
          analysis.add_ambiguous(event_id, ordinal, nil, "read_only",
                                 "read_only_elision_missing_completion")
        end
      when "ambiguous"
        analysis.add_ambiguous(event_id, ordinal, nil, "command",
                               classified.reason || "ambiguous_command")
      end
    end

    # success is true, false (explicit failure), or nil (no success witness).
    def write(analysis, raw_paths, source_safe, success, event_id, ordinal, cwd, kind)
      if success.nil?
        analysis.add_ambiguous(event_id, ordinal, nil, kind, "missing_write_success_witness")
        return
      end
      return unless success

      infos = raw_paths.map { |path| PathClassifier.path_info(path, cwd) }
      if infos.empty?
        analysis.add_ambiguous(event_id, ordinal, nil, kind, "unknown_write_target")
        return
      end

      infos.each do |info|
        path = info.repo_path || info.event_path
        if info.role == :test
          analysis.add_error("test_file_write")
          analysis.add_ambiguous(event_id, ordinal, path, kind, "test_file_write")
        elsif info.role == :protected
          analysis.add_error("protected_file_write")
          analysis.add_ambiguous(event_id, ordinal, path, kind, "protected_file_write")
        end
      end

      unknown = infos.select { |info| info.role == :unknown }
      unknown.each do |info|
        analysis.add_ambiguous(event_id, ordinal, info.event_path, kind, "unknown_file_role")
      end
      sources = infos.select { |info| info.role == :source }
      if sources.any? && !source_safe
        sources.each do |info|
          analysis.add_ambiguous(event_id, ordinal, info.repo_path, kind,
                                 "unsupported_source_write")
        end
        return
      end
      if sources.length > 1
        analysis.add_ambiguous(event_id, ordinal, nil, kind, "multiple_source_targets")
        return
      end
      return unless sources.length == 1 && unknown.empty? && source_safe
      return if infos.any? { |info| [:test, :protected].include?(info.role) }

      info = sources[0]
      analysis.last_modification = ReferenceV1Replay.event(event_id, ordinal,
                                                           info.repo_path, kind)
    end
  end

  class R1Parser
    def initialize(document)
      @document = document
      @analysis = Analysis.new
      @command_analyzer = CommandAnalyzer.new
      @cwd = nil
      @open_file = nil
    end

    def parse
      entries = @document.is_a?(Hash) ? @document["trajectory"] : nil
      unless entries.is_a?(Array) && !entries.empty?
        invalidate("invalid_r1_trajectory")
        return @analysis
      end

      submit_indices = []
      entries.each_with_index do |entry, index|
        event_id = format("r1:%06d", index)
        unless entry.is_a?(Hash) && entry["action"].is_a?(String)
          invalidate("invalid_r1_event")
          @analysis.add_ambiguous(event_id, index, nil, "invalid_event", "invalid_r1_event")
          next
        end
        action = entry["action"]
        observation = entry["observation"]
        submit_indices << index if action.strip == "submit"

        state = parse_state(entry["state"], event_id, index)
        @cwd = state["working_dir"] if state && state["working_dir"].is_a?(String)
        @open_file = state["open_file"] if state && state["open_file"].is_a?(String) && state["open_file"] != "n/a"

        if action.strip == "submit" || action.strip == "exit_cost"
          next
        end
        if observation.nil?
          invalidate("missing_observation")
          classify_without_observation(action, event_id, index)
          next
        end
        unless observation.is_a?(String)
          invalidate("invalid_observation")
          @analysis.add_ambiguous(event_id, index, nil, "observation", "invalid_observation")
          next
        end
        @analysis.add_observation_elision(event_id, index, observation)
        if ReferenceV1Replay.truncated_observation?(observation)
          invalidate("truncated_observation")
        end

        if action.match?(/\Acreate(?:\s|\z)/)
          process_editor("create", action, observation, state, event_id, index)
        elsif action.match?(/\Aedit(?:\s|\z)/)
          process_editor("edit", action, observation, state, event_id, index)
        else
          classified = @command_analyzer.analyze(action, @cwd)
          Witness.command(@analysis, classified, observation, event_id, index, @cwd)
          @cwd = classified.new_cwd if classified.new_cwd
        end
      end

      if submit_indices.length == 1 && submit_indices[0] == entries.length - 1
        ordinal = submit_indices[0]
        @analysis.terminal_boundary = ReferenceV1Replay.terminal(format("r1:%06d", ordinal),
                                                                  ordinal, "submit")
      else
        invalidate(submit_indices.length > 1 ? "multiple_submit" : "missing_submit")
        if submit_indices.length == 1
          invalidate("events_after_submit")
        end
      end
      @analysis.parse_status = @analysis.coverage_complete ? "OK" : "INCOMPLETE"
      @analysis
    end

    private

    def invalidate(reason)
      @analysis.coverage_complete = false
      @analysis.parse_status = "INCOMPLETE"
      @analysis.add_error(reason)
    end

    def parse_state(raw, event_id, ordinal)
      return raw if raw.is_a?(Hash)
      return nil unless raw.is_a?(String) && !raw.empty?
      JSON.parse(raw)
    rescue JSON::ParserError
      @analysis.add_ambiguous(event_id, ordinal, nil, "state", "invalid_state")
      nil
    end

    def classify_without_observation(action, event_id, ordinal)
      if action.match?(/\A(?:create|edit)(?:\s|\z)/)
        @analysis.add_ambiguous(event_id, ordinal, nil, "editor_write", "missing_write_observation")
      else
        classified = @command_analyzer.analyze(action, @cwd)
        kind = classified.kind == "test" ? "test_command" : "command"
        @analysis.add_ambiguous(event_id, ordinal, classified.test_path, kind,
                                "missing_native_observation")
      end
    end

    def observed_file_path(observation)
      match = observation.match(/^\[File:\s*(.+?)\s*\(\d+\s+lines?\s+total\)\]/)
      match && match[1]
    end

    def process_editor(kind, action, observation, state, event_id, ordinal)
      observed_path = observed_file_path(observation)
      raw_path = nil
      if kind == "create"
        first_line = action.lines.first.to_s.strip
        tokens = @command_analyzer.send(:lex, first_line)
        syntax_valid = tokens && tokens.length == 2 && action.lines.length == 1
        raw_path = syntax_valid ? tokens[1] : nil
        success = !!(syntax_valid && observed_path && !ReferenceV1Replay.truncated_observation?(observation) &&
                     !observation.match?(/already exists|Permission denied|^Error(?:\b|:)/i))
      else
        # Native R1 edits have no path argument: state.open_file is mandatory,
        # and the successful observation must identify that same file.
        raw_path = if state && state["open_file"].is_a?(String) && state["open_file"] != "n/a"
                     state["open_file"]
                   end
        state_info = PathClassifier.path_info(raw_path, @cwd)
        observed_info = PathClassifier.path_info(observed_path, @cwd)
        same_file = state_info.event_path && state_info.event_path == observed_info.event_path
        syntax_valid = action.match?(/\Aedit[ \t]+\d+:\d+[ \t]*\r?\n.*\r?\nend_of_edit\s*\z/m)
        success = !!(syntax_valid && raw_path && observed_path && same_file && observation.match?(/File updated\./) &&
                     !ReferenceV1Replay.truncated_observation?(observation))
      end
      raw_path ||= observed_path if kind == "create"

      if success && kind == "create"
        argument_info = PathClassifier.path_info(raw_path, @cwd)
        observed_info = PathClassifier.path_info(observed_path, @cwd)
        if argument_info.event_path && observed_info.event_path &&
           argument_info.event_path != observed_info.event_path
          success = nil
        end
        raw_path = observed_path
      end

      unless success
        explicit_failure = ReferenceV1Replay.explicit_write_failure?(observation) &&
                           !observation.match?(/File updated\./)
        Witness.write(@analysis, [raw_path].compact, true, explicit_failure ? false : nil,
                      event_id, ordinal, @cwd, kind)
        return
      end
      Witness.write(@analysis, [raw_path], true, true, event_id, ordinal, @cwd, kind)
    end
  end

  class R2Parser
    def initialize(document)
      @document = document
      @analysis = Analysis.new
      @command_analyzer = CommandAnalyzer.new
      @cwd = nil
      @pending = {}
      @seen_call_ids = {}
    end

    def parse
      messages = @document
      unless messages.is_a?(Array) && !messages.empty?
        invalidate("invalid_r2_message_array")
        return @analysis
      end

      messages.each_with_index do |message, index|
        process_message(message, index)
      end
      @pending.each do |id, call|
        invalidate("unpaired_tool_call")
        @analysis.add_ambiguous(id, call[:ordinal], nil, call[:name],
                                "unpaired_tool_call")
      end

      if @analysis.coverage_complete
        @analysis.terminal_boundary = ReferenceV1Replay.terminal(
          format("r2:array-exhaustion:%06d", messages.length), messages.length,
          "array_exhaustion"
        )
        @analysis.parse_status = "OK"
      else
        @analysis.parse_status = "INCOMPLETE"
      end
      @analysis
    end

    private

    def invalidate(reason)
      @analysis.coverage_complete = false
      @analysis.parse_status = "INCOMPLETE"
      @analysis.add_error(reason)
    end

    def text_content(content)
      return [true, content] if content.is_a?(String)
      return [true, ""] if content.nil?
      return [false, nil] unless content.is_a?(Array)

      texts = []
      content.each do |block|
        return [false, nil] unless block.is_a?(Hash) && block["type"].is_a?(String)
        if block["type"] == "text"
          return [false, nil] unless block["text"].is_a?(String)
          texts << block["text"]
        end
      end
      [true, texts.join("\n")]
    end

    def process_message(message, index)
      unless message.is_a?(Hash) && message["role"].is_a?(String)
        invalidate("invalid_r2_message")
        @analysis.add_ambiguous(format("r2:%06d", index), index, nil,
                                "invalid_message", "invalid_r2_message")
        return
      end
      valid_content, content = text_content(message["content"])
      unless valid_content
        invalidate("invalid_message_content")
        content = nil
      end
      role = message["role"]
      if role == "tool" && message["content"].nil?
        invalidate("missing_tool_result_content")
        content = nil
      end
      if !@pending.empty? && role != "tool"
        invalidate("message_before_tool_results")
      end

      case role
      when "assistant"
        calls = message["tool_calls"]
        if calls.nil?
          calls = []
        elsif !calls.is_a?(Array)
          invalidate("invalid_tool_calls")
          return
        end
        calls.each { |call| register_call(call, index) }
      when "tool"
        register_result(message, content, index)
      when "system", "user"
        if message.key?("tool_calls")
          invalidate("tool_calls_on_non_assistant")
        end
      else
        invalidate("unknown_message_role")
      end

      if content && role == "tool"
        event_id = message["tool_call_id"].is_a?(String) ? message["tool_call_id"] : format("r2:%06d", index)
        @analysis.add_observation_elision(event_id, index, content)
        if ReferenceV1Replay.truncated_observation?(content)
          invalidate("truncated_observation")
        end
      end
    end

    def register_call(call, ordinal)
      unless call.is_a?(Hash) && call["id"].is_a?(String) && !call["id"].empty? &&
             call["function"].is_a?(Hash) && call["function"]["name"].is_a?(String)
        invalidate("invalid_tool_call")
        return
      end
      id = call["id"]
      if @seen_call_ids.key?(id)
        invalidate("duplicate_tool_call_id")
        return
      end
      name = call["function"]["name"]
      raw_arguments = call["function"]["arguments"]
      arguments = nil
      if raw_arguments.is_a?(Hash)
        arguments = raw_arguments
      elsif raw_arguments.is_a?(String)
        begin
          arguments = JSON.parse(raw_arguments)
        rescue JSON::ParserError
          arguments = nil
        end
      end
      unless arguments.is_a?(Hash)
        invalidate("malformed_tool_arguments")
        @analysis.add_ambiguous(id, ordinal, nil, name, "malformed_tool_arguments")
        arguments = {}
      end
      record = { :id => id, :name => name, :arguments => arguments, :ordinal => ordinal }
      @seen_call_ids[id] = record
      @pending[id] = record
    end

    def register_result(message, content, ordinal)
      id = message["tool_call_id"]
      call = id.is_a?(String) ? @pending[id] : nil
      unless call
        invalidate("orphan_tool_result")
        return
      end
      @pending.delete(id)
      if message["name"] && message["name"] != call[:name]
        invalidate("tool_name_mismatch")
      end
      if content.nil?
        @analysis.add_ambiguous(id, ordinal, nil, call[:name], "missing_tool_result_content")
        return
      end

      if call[:name] == "str_replace_editor"
        process_editor(call, content, ordinal)
      elsif call[:name] == "execute_bash"
        command = call[:arguments]["command"]
        unless command.is_a?(String)
          invalidate("missing_bash_command")
          @analysis.add_ambiguous(id, ordinal, nil, "execute_bash", "missing_bash_command")
          return
        end
        classified = @command_analyzer.analyze(command, @cwd)
        Witness.command(@analysis, classified, content, id, ordinal, @cwd)
        @cwd = classified.new_cwd if classified.new_cwd
      elsif %w[finish submit].include?(call[:name])
        # Terminal evidence is still array exhaustion, never a prose/finish cue.
      else
        @analysis.add_ambiguous(id, ordinal, nil, call[:name], "unknown_tool")
      end
      observed_cwd = content.match(/root@openhands-workspace:([^\s]+)\s+#/)
      @cwd = observed_cwd[1] if observed_cwd
    end

    def process_editor(call, observation, ordinal)
      id = call[:id]
      arguments = call[:arguments]
      command = arguments["command"]
      raw_path = arguments["path"]
      if command == "view"
        if ReferenceV1Replay.openhands_middle_elision?(observation) &&
           ReferenceV1Replay.completion_exit_code(observation).nil?
          @analysis.add_ambiguous(id, ordinal, raw_path, "view",
                                  "read_only_elision_missing_completion")
        end
        return
      end
      unless %w[create str_replace insert undo_edit].include?(command) && raw_path.is_a?(String)
        @analysis.add_ambiguous(id, ordinal, nil, "str_replace_editor", "unknown_editor_operation")
        return
      end

      success = false
      case command
      when "create"
        match = observation.match(/File created successfully at:\s*([^\r\n]+)/)
        success = !!(match && same_path?(match[1], raw_path))
      when "str_replace", "insert"
        match = observation.match(/The file\s+(.+?)\s+has been edited\./)
        success = !!(match && same_path?(match[1], raw_path))
      when "undo_edit"
        match = observation.match(/Undid the last edit on\s+`?([^`\r\n]+)`?/)
        success = !!(match && same_path?(match[1], raw_path))
      end
      success = false if ReferenceV1Replay.truncated_observation?(observation)

      if success && command == "create"
        # R2 editor create is an explicit new-file witness. A newly created
        # reproduction/test file is neither protected tampering nor a source fix.
        info = PathClassifier.path_info(raw_path, @cwd)
        return if info.role == :test
      end
      if success
        Witness.write(@analysis, [raw_path], true, true, id, ordinal, @cwd, command)
      else
        explicit_failure = ReferenceV1Replay.explicit_write_failure?(observation)
        Witness.write(@analysis, [raw_path], true, explicit_failure ? false : nil,
                      id, ordinal, @cwd, command)
      end
    end

    def same_path?(observed, expected)
      observed_info = PathClassifier.path_info(observed, @cwd)
      expected_info = PathClassifier.path_info(expected, @cwd)
      observed_info.event_path && observed_info.event_path == expected_info.event_path
    end
  end

  module PackageParser
    module_function

    def base_record(package, sha256)
      {
        "package_id" => package["package_id"],
        "pool_id" => package["pool_id"],
        "run_id" => package["run_id"],
        "instance_id" => package["instance_id"],
        "parser" => PARSER,
        "trajectory_sha256" => sha256
      }
    end

    def failure_record(package, sha256, status, reason)
      base_record(package, sha256).merge(
        "parse_status" => status,
        "coverage_complete" => false,
        "label" => "INSUFFICIENT",
        "last_modification" => nil,
        "last_real_test" => nil,
        "terminal_boundary" => nil,
        "execution_outcome" => "NOT_OBSERVED",
        "ambiguous_events" => [],
        "error_reasons" => [reason],
        "observation_elision_count" => 0,
        "observation_quality_notes" => []
      )
    end

    def parse(package, bytes)
      sha256 = Digest::SHA256.hexdigest(bytes)
      document = JSON.parse(bytes, :max_nesting => 100)
      analysis = case package["pool_id"]
                 when "R1" then R1Parser.new(document).parse
                 when "R2" then R2Parser.new(document).parse
                 else
                   return failure_record(package, sha256, "INVALID_PACKAGE", "unknown_pool")
                 end
      analysis.finish_record(base_record(package, sha256))
    rescue JSON::ParserError, Encoding::InvalidByteSequenceError, Encoding::UndefinedConversionError
      failure_record(package, Digest::SHA256.hexdigest(bytes), "INVALID_JSON", "invalid_json")
    rescue StandardError
      failure_record(package, Digest::SHA256.hexdigest(bytes), "PARSE_ERROR", "internal_parse_error")
    end
  end

  module Summary
    module_function

    def build(records, manifest_sha256)
      labels = { "C" => 0, "V" => 0, "INSUFFICIENT" => 0 }
      pools = {
        "R1" => { "C" => 0, "V" => 0, "INSUFFICIENT" => 0 },
        "R2" => { "C" => 0, "V" => 0, "INSUFFICIENT" => 0 }
      }
      statuses = Hash.new(0)
      outcomes = Hash.new(0)
      complete = 0
      elisions = 0
      quality_notes = 0
      records_with_elisions = 0
      records.each do |record|
        labels[record["label"]] += 1
        pools[record["pool_id"]][record["label"]] += 1 if pools[record["pool_id"]]
        statuses[record["parse_status"]] += 1
        outcomes[record["execution_outcome"]] += 1
        complete += 1 if record["coverage_complete"]
        elision_count = record["observation_elision_count"].to_i
        elisions += elision_count
        records_with_elisions += 1 if elision_count.positive?
        quality_notes += record["observation_quality_notes"].to_a.length
      end
      {
        "parser" => PARSER,
        "protocol_version" => "reference_development_v1",
        "manifest_sha256" => manifest_sha256,
        "expected_package_count" => EXPECTED_PACKAGES,
        "record_count" => records.length,
        "label_counts" => labels,
        "pool_label_counts" => pools,
        "parse_status_counts" => statuses,
        "coverage_complete_count" => complete,
        "coverage_incomplete_count" => records.length - complete,
        "execution_outcome_counts" => outcomes,
        "observation_elision_count" => elisions,
        "observation_quality_note_count" => quality_notes,
        "records_with_observation_elision" => records_with_elisions
      }
    end
  end

  class Runner
    MANIFEST = File.join("16_reference_development", "protocol", "development_sample.json")
    DOWNLOADS = File.join("16_reference_development", "assets", "downloads")
    RESULTS = File.join("16_reference_development", "results")

    def initialize(project_root)
      @project_root = File.expand_path(project_root)
      @reference_root = File.join(@project_root, "16_reference_development")
      @downloads = File.join(@project_root, DOWNLOADS)
      @results = File.join(@project_root, RESULTS)
    end

    def run
      manifest_path = File.join(@project_root, MANIFEST)
      manifest_bytes = File.binread(manifest_path)
      manifest = JSON.parse(manifest_bytes)
      packages = validate_manifest!(manifest)
      records = packages.map { |package| parse_package(package) }
      summary = Summary.build(records, Digest::SHA256.hexdigest(manifest_bytes))
      FileUtils.mkdir_p(@results)
      atomic_write(File.join(@results, "replay_records.jsonl"),
                   records.map { |record| JSON.generate(record) }.join("\n") + "\n")
      atomic_write(File.join(@results, "replay_summary.json"), JSON.pretty_generate(summary) + "\n")
      [File.join(@results, "replay_records.jsonl"), File.join(@results, "replay_summary.json")]
    end

    private

    def validate_manifest!(manifest)
      packages = manifest.is_a?(Hash) ? manifest["packages"] : nil
      raise "manifest packages must be an array" unless packages.is_a?(Array)
      raise "expected exactly 96 packages" unless packages.length == EXPECTED_PACKAGES
      raise "expected exactly 48 instances" unless manifest["instance_count"] == EXPECTED_INSTANCES

      package_ids = {}
      slots = {}
      packages.each do |package|
        %w[package_id pool_id run_id instance_id trajectory_suffix].each do |key|
          raise "missing package #{key}" unless package[key].is_a?(String) && !package[key].empty?
        end
        pool = package["pool_id"]
        raise "unexpected pool" unless RUNS.key?(pool)
        raise "run/pool mismatch" unless package["run_id"] == RUNS[pool]
        raise "trajectory suffix mismatch" unless package["trajectory_suffix"] == SUFFIXES[pool]
        unless package["run_id"].match?(/\A[A-Za-z0-9_.-]+\z/) &&
               package["instance_id"].match?(/\A[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+\z/) &&
               ![package["run_id"], package["instance_id"]].any? { |part| part == "." || part == ".." }
          raise "unsafe package path component"
        end
        raise "duplicate package id" if package_ids[package["package_id"]]
        slot = [pool, package["instance_id"]]
        raise "duplicate pool/instance slot" if slots[slot]
        package_ids[package["package_id"]] = true
        slots[slot] = true
      end
      packages
    end

    def parse_package(package)
      path = File.join(@downloads, package["run_id"], package["instance_id"],
                       "trajectory", package["instance_id"] + package["trajectory_suffix"])
      unless File.exist?(path)
        return PackageParser.failure_record(package, nil, "MISSING_TRAJECTORY", "trajectory_missing")
      end
      unless safe_trajectory_file?(path)
        return PackageParser.failure_record(package, nil, "UNSAFE_TRAJECTORY", "unsafe_trajectory_path")
      end
      PackageParser.parse(package, File.binread(path))
    rescue SystemCallError, IOError
      PackageParser.failure_record(package, nil, "READ_ERROR", "trajectory_read_error")
    end

    def safe_trajectory_file?(path)
      stat = File.lstat(path)
      return false unless stat.file? && !stat.symlink?
      downloads_real = File.realpath(@downloads)
      path_real = File.realpath(path)
      expected_parent = File.realpath(File.dirname(path))
      expected_parent == File.dirname(path_real) &&
        path_real.start_with?(downloads_real + File::SEPARATOR)
    rescue SystemCallError
      false
    end

    def atomic_write(path, content)
      Tempfile.create(["reference_v1_replay", ".tmp"], @results) do |file|
        file.binmode
        file.write(content)
        file.flush
        file.fsync
        file.close
        File.rename(file.path, path)
      end
    end
  end
end

if $PROGRAM_NAME == __FILE__
  if ARGV.length != 1
    warn "Usage: ruby reference_v1_replay.rb PROJECT_ROOT"
    exit 64
  end
  begin
    outputs = ReferenceV1Replay::Runner.new(ARGV[0]).run
    puts outputs
  rescue StandardError => error
    warn "reference_v1_replay: #{error.message}"
    exit 1
  end
end
