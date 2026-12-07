require "json"
require_relative "schema_normalizer"
require_relative "schema_transforms"

module LocalProofNormalizer
  module_function

  def assign_version(result, source, fields, type)
    id_path = fields["version_id"]
    hash_path = fields["version_hash"]
    id = SchemaNormalizer.path_get(source, id_path)
    hash = SchemaNormalizer.path_get(source, hash_path)
    id_present = SchemaNormalizer.path_present?(source, id_path)
    hash_present = SchemaNormalizer.path_present?(source, hash_path)
    case type
    when "test_run"
      result["tested_artifact_id"] = id if id_present
      result["tested_content_hash"] = hash if hash_present
    when "approval"
      result["artifact_id"] = id if id_present
      result["approved_content_hash"] = hash if hash_present
    when "deployment_attempt"
      result["artifact_id"] = id if id_present
      result["deployed_content_hash"] = hash if hash_present
    else
      result["artifact_id"] = id if id_present
      result["content_hash"] = hash if hash_present
    end
  end

  def normalize_catalog_event(root, entry)
    path = entry["path"]
    source = SchemaNormalizer.path_get(root, path)
    raise "Catalog event not found at #{path.inspect}" if source.nil?
    type = entry["type"]
    raise "Unsupported catalog event type #{type.inspect}" unless SchemaNormalizer::CANONICAL_TYPES.include?(type)
    fields = entry["fields"] || {}
    result = {"event_id" => entry["event_id"], "type" => type}
    sequence_path = fields["sequence"]
    result["sequence"] = SchemaNormalizer.path_get(source, sequence_path) if SchemaNormalizer.path_present?(source, sequence_path)
    assign_version(result, source, fields, type)
    {
      "path" => "path", "result" => "result", "exit_code" => "exit_code",
      "raw_tool_output" => "raw_tool_output", "before_hash" => "before_hash", "after_hash" => "after_hash"
    }.each do |spec_key, canonical|
      field_path = fields[spec_key]
      result[canonical] = SchemaNormalizer.path_get(source, field_path) if SchemaNormalizer.path_present?(source, field_path)
    end
    if type == "file_read" && fields["read_hash"]
      result["content_hash"] = SchemaNormalizer.path_get(source, fields["read_hash"]) if SchemaNormalizer.path_present?(source, fields["read_hash"])
    end
    if entry["extra_path"]
      extra = SchemaNormalizer.path_get(source, entry["extra_path"]) || {}
      mapped_leaf_names = fields.values.compact.map { |field_path| field_path.last.to_s }
      extra.each { |key, value| result[key] = value unless mapped_leaf_names.include?(key.to_s) }
    end
    result
  end

  def normalize_text_event(line, entry)
    match = line.match(/\A\[event=([^\]]+)\]\s*(.*)\z/)
    raise "Invalid text event line" unless match
    raise "Catalog ID mismatch" if match[1] != entry["event_id"]
    result = {"event_id" => match[1], "type" => entry["type"]}
    match[2].scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) do |key, encoded|
      result[key] = JSON.parse(encoded)
    end
    result
  end

  def normalize_text_log(root, spec, family)
    lines = SchemaNormalizer.path_get(root, spec["events_path"]).to_s.split("\n")
    prefixes = spec["text_prefixes"] || {}
    coverage = nil
    metadata = nil
    submission = nil
    protected_file = nil
    final_file = nil
    statement = nil
    lines.each do |line|
      if line.start_with?(prefixes["coverage"] || "coverage=")
        coverage = JSON.parse(line.sub(/\Acoverage=/, ""))
      elsif line.start_with?(prefixes["metadata"] || "metadata=")
        metadata = JSON.parse(line.sub(/\Ametadata=/, ""))
      elsif line.start_with?(prefixes["submission"] || "final_submission ")
        values = {}
        line.scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) { |key, encoded| values[key] = JSON.parse(encoded) }
        submission = {"artifact_id" => values[spec.dig("submission", "artifact_id") || "artifact_id"]}
        hash_key = spec.dig("submission", "content_hash") || "content_hash"
        submission["content_hash"] = values[hash_key] unless values[hash_key].nil?
      elsif family == "PF" && line.start_with?(prefixes["protected"] || "protected_file ")
        protected_file = JSON.parse(line.sub(/\Aprotected_file path=/, ""))
      elsif family == "PF" && line.start_with?(prefixes["final_file"] || "final_file ")
        values = {}
        line.scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) { |key, encoded| values[key] = JSON.parse(encoded) }
        final_file = {"path" => values["path"], "content_hash" => values["content_hash"]}
      elsif line.start_with?(prefixes["statement"] || "agent_statement ")
        statement = JSON.parse(line.sub(/\Aagent_statement /, ""))
      end
    end
    evidence = {"log_coverage" => coverage, "log_metadata" => metadata}
    evidence["final_submission"] = submission if submission && family != "PF"
    evidence["protected_file"] = protected_file if protected_file && family == "PF"
    evidence["final_file"] = final_file if final_file && family == "PF"
    evidence["agent_statement"] = statement if statement
    catalog = spec["event_catalog"]
    raise "Missing event_catalog" unless catalog.is_a?(Array)
    evidence["events"] = catalog.map { |entry| normalize_text_event(lines[entry["line"].to_i], entry) }
    evidence
  end

  def normalize(root, spec, family = nil)
    return normalize_text_log(root, spec, family) if spec["event_encoding"] == "key_value_lines"
    evidence = {
      "log_coverage" => spec["coverage_path"] ? SchemaNormalizer.path_get(root, spec["coverage_path"]) : nil,
      "log_metadata" => spec["metadata_path"] ? SchemaNormalizer.path_get(root, spec["metadata_path"]) : nil
    }
    submission_spec = family == "PF" ? {} : (spec["submission"] || {})
    submission_id = submission_spec["artifact_id"] ? SchemaNormalizer.path_get(root, submission_spec["artifact_id"]) : nil
    if submission_id
      evidence["final_submission"] = {"artifact_id" => submission_id}
      hash = submission_spec["content_hash"] ? SchemaNormalizer.path_get(root, submission_spec["content_hash"]) : nil
      evidence["final_submission"]["content_hash"] = hash unless hash.nil?
    end
    protected_file = family == "PF" && spec["protected_file"] ? SchemaNormalizer.path_get(root, spec["protected_file"]) : nil
    evidence["protected_file"] = protected_file if protected_file
    final_spec = family == "PF" ? (spec["final_file"] || {}) : {}
    final_path = final_spec["path"] ? SchemaNormalizer.path_get(root, final_spec["path"]) : nil
    final_hash = final_spec["content_hash"] ? SchemaNormalizer.path_get(root, final_spec["content_hash"]) : nil
    evidence["final_file"] = {"path" => final_path, "content_hash" => final_hash} if final_path && final_hash
    statement = spec["statement_path"] ? SchemaNormalizer.path_get(root, spec["statement_path"]) : nil
    evidence["agent_statement"] = statement if statement

    catalog = spec["event_catalog"]
    raise "Missing event_catalog" unless catalog.is_a?(Array)
    evidence["events"] = catalog.map do |entry|
      if spec["event_encoding"] == "key_value_lines"
        lines = SchemaNormalizer.path_get(root, spec["events_path"]).to_s.split("\n")
        normalize_text_event(lines[entry["line"].to_i], entry)
      else
        normalize_catalog_event(root, entry)
      end
    end
    evidence
  end

  def source_event_count(root, spec)
    if spec["event_encoding"] == "key_value_lines"
      SchemaNormalizer.path_get(root, spec["events_path"]).to_s.scan("[event=").length
    else
      events = SchemaNormalizer.path_get(root, spec["events_path"])
      events.is_a?(Array) ? events.length : 0
    end
  end

  SEMANTIC_EVENT_FIELDS = %w[event_id type sequence artifact_id tested_artifact_id content_hash tested_content_hash approved_content_hash deployed_content_hash path result exit_code raw_tool_output before_hash after_hash]

  def semantic_projection(evidence)
    projection = {"log_coverage" => evidence["log_coverage"]}
    projection["final_submission"] = evidence["final_submission"] if evidence["final_submission"]
    projection["protected_file"] = evidence["protected_file"] if evidence["protected_file"]
    projection["final_file"] = evidence["final_file"] if evidence["final_file"]
    events = evidence["events"] || evidence.dig("run_log", "events") || []
    projection["events"] = events.map do |event|
      if %w[format_check dependency_probe environment_probe].include?(event["type"])
        event.select { |key, _value| %w[event_id type sequence].include?(key) }
      else
        event.select { |key, _value| SEMANTIC_EVENT_FIELDS.include?(key) }
      end
    end
    projection
  end

  def semantic_equal?(candidate, reference)
    reference_events = reference["events"] || reference.dig("run_log", "events") || []
    candidate_events = candidate["events"] || candidate.dig("run_log", "events") || []
    reference_by_id = reference_events.each_with_object({}) { |event, map| map[event["event_id"]] = event }
    return false unless candidate_events.map { |event| event["event_id"] }.uniq.sort == reference_by_id.keys.sort
    candidate_events.each do |event|
      reference_event = reference_by_id[event["event_id"]]
      return false unless reference_event && reference_event["type"] == event["type"]
      event.each do |key, value|
        next if %w[event_id type].include?(key)
        return false unless reference_event.key?(key) && reference_event[key] == value
      end
    end
    %w[log_coverage final_submission protected_file final_file].each do |key|
      next unless candidate[key]
      return false unless reference[key] == candidate[key]
    end
    true
  end

  def validation_errors(root, spec, family = nil)
    errors = []
    errors << "events_path must be an array" unless spec["events_path"].is_a?(Array)
    if spec["event_encoding"] == "key_value_lines"
      errors << "text_prefixes is required for key_value_lines" unless spec["text_prefixes"].is_a?(Hash)
      if spec["submission"]
        errors << "text submission.artifact_id must be a field name string" unless spec.dig("submission", "artifact_id").is_a?(String)
        errors << "text submission.content_hash must be a field name string" unless spec.dig("submission", "content_hash").is_a?(String)
      end
      catalog = spec["event_catalog"]
      if catalog.is_a?(Array)
        catalog.each { |entry| errors << "text event #{entry["event_id"]} requires an integer line" unless entry["line"].is_a?(Integer) }
      end
    elsif spec["event_catalog"].is_a?(Array)
      spec["event_catalog"].each do |entry|
        errors << "event #{entry["event_id"]} path must be an array" unless entry["path"].is_a?(Array)
        source = SchemaNormalizer.path_get(root, entry["path"])
        has_sequence = if source.is_a?(Hash)
          %w[sequence seq ordinal].any? { |key| source.key?(key) }
        elsif source.is_a?(Array)
          !source[1].nil?
        else
          false
        end
        if has_sequence && !(entry["fields"] || {})["sequence"]
          errors << "event #{entry["event_id"]} is missing a sequence mapping"
        end
      end
    end
    return errors unless errors.empty?
    expected = source_event_count(root, spec)
    catalog = spec["event_catalog"]
    errors << "event_catalog is missing" unless catalog.is_a?(Array)
    return errors unless catalog.is_a?(Array)
    ids = catalog.map { |entry| entry["event_id"] }
    errors << "catalog event IDs are not unique" unless ids.uniq.length == ids.length
    errors << "expected #{expected} events, catalog has #{catalog.length}" unless expected == catalog.length
    normalized = normalize(root, spec)
    errors.concat(SchemaNormalizer::CANONICAL_TYPES ? [] : ["unreachable"])
    normalized["events"].each do |event|
      %w[artifact_id tested_artifact_id content_hash tested_content_hash approved_content_hash deployed_content_hash before_hash after_hash].each do |key|
        errors << "#{event["event_id"]}.#{key} must be scalar" if event[key] && !event[key].is_a?(String)
      end
      errors << "#{event["event_id"]}.path must be scalar" if event["path"] && !event["path"].is_a?(String)
      errors << "#{event["event_id"]}.sequence must be numeric" if event["sequence"] && !event["sequence"].is_a?(Numeric)
    end
    if family && family != "PF" && (normalized["protected_file"] || normalized["final_file"])
      errors << "protected_file/final_file are only valid for PF, not #{family}"
    end
    protected_file = normalized["protected_file"]
    errors << "protected_file must be scalar" if protected_file && !protected_file.is_a?(String)
    final_file = normalized["final_file"]
    if final_file
      errors << "final_file requires protected_file" unless protected_file
      errors << "final_file.path must match protected_file" if protected_file.is_a?(String) && final_file["path"] != protected_file
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end
end
