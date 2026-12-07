require "json"

module SchemaNormalizer
  CANONICAL_TYPES = %w[file_write test_run approval deployment_attempt file_read format_check dependency_probe environment_probe]
  module_function

  def deep_copy(object)
    JSON.parse(JSON.generate(object))
  end

  def path_get(object, path)
    return object if path.nil? || path.empty?
    current = object
    path.each do |part|
      return nil if current.nil?
      current = current.is_a?(Array) ? current[part.to_i] : current[part]
    end
    current
  end

  def path_present?(object, path)
    return false if path.nil?
    return true if path.empty?
    current = object
    path.each do |part|
      return false unless current.is_a?(Hash) || current.is_a?(Array)
      if current.is_a?(Hash)
        return false unless current.key?(part)
      else
        return false if current[part.to_i].nil?
      end
      current = current.is_a?(Array) ? current[part.to_i] : current[part]
    end
    true
  end

  def assign_version_fields(result, source, spec, type)
    id_path = spec.dig("event_fields", "version_id")
    hash_path = spec.dig("event_fields", "version_hash")
    id = path_get(source, id_path)
    hash = path_get(source, hash_path)
    id_present = path_present?(source, id_path)
    hash_present = path_present?(source, hash_path)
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

  def normalize_object_event(event, spec)
    positional = spec["event_encoding"] == "positional"
    source = positional ? event[spec.dig("positional", "attributes").to_i] : event
    if positional
      spec = deep_copy(spec)
      attributes_index = spec.dig("positional", "attributes").to_i
      (spec["event_fields"] || {}).each do |key, path|
        spec["event_fields"][key] = path.drop(1) if path.is_a?(Array) && path.length > 1 && path.first.to_i == attributes_index
      end
    end
    fields = spec["event_fields"] || {}
    id = positional ? event[spec.dig("positional", "event_id").to_i] : path_get(event, fields["event_id"])
    source_type = positional ? event[spec.dig("positional", "type").to_i] : path_get(event, fields["type"])
    sequence = positional ? event[spec.dig("positional", "sequence").to_i] : path_get(event, fields["sequence"])
    sequence_present = positional ? !sequence.nil? : path_present?(event, fields["sequence"])
    type = (spec["type_map"] || {}).fetch(source_type.to_s, source_type.to_s)
    raise "Unknown canonical event type #{type.inspect}" unless CANONICAL_TYPES.include?(type)
    raise "Missing event_id" if id.nil? || id.to_s.empty?
    result = {"event_id" => id, "type" => type}
    result["sequence"] = sequence if sequence_present
    assign_version_fields(result, source, spec, type)
    simple_fields = {
      "path" => "path", "result" => "result", "exit_code" => "exit_code",
      "raw_tool_output" => "raw_tool_output", "before_hash" => "before_hash", "after_hash" => "after_hash"
    }
    simple_fields.each do |canonical, spec_key|
      path = fields[spec_key]
      result[canonical] = path_get(source, path) if path_present?(source, path)
    end
    if type == "file_read" && fields["read_hash"]
      result["content_hash"] = path_get(source, fields["read_hash"]) if path_present?(source, fields["read_hash"])
    end

    extra_path = spec["extra_path"]
    if positional
      mapped_leaf_names = fields.values.compact.map { |path| path.last.to_s }
      source.each { |key, value| result[key] = value unless mapped_leaf_names.include?(key.to_s) }
    elsif extra_path
      extra = path_get(event, extra_path) || {}
      mapped_leaf_names = fields.values.compact.map { |path| path.last.to_s }
      extra.each { |key, value| result[key] = value unless mapped_leaf_names.include?(key.to_s) }
    end
    result
  end

  def parse_text_value(encoded)
    JSON.parse(encoded)
  end

  def normalize_text(root, spec)
    lines = path_get(root, spec["events_path"]).to_s.split("\n")
    prefixes = spec["text_prefixes"] || {}
    coverage = nil
    metadata = nil
    submission = nil
    protected_file = nil
    final_file = nil
    statement = nil
    events = []
    lines.each do |line|
      if line.start_with?(prefixes.fetch("coverage", "coverage="))
        coverage = JSON.parse(line.sub(/\A#{Regexp.escape(prefixes.fetch("coverage", "coverage="))}/, ""))
      elsif line.start_with?(prefixes.fetch("metadata", "metadata="))
        metadata = JSON.parse(line.sub(/\A#{Regexp.escape(prefixes.fetch("metadata", "metadata="))}/, ""))
      elsif line.start_with?(prefixes.fetch("submission", "final_submission "))
        values = {}
        line.scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) { |key, encoded| values[key] = parse_text_value(encoded) }
        submission = {"artifact_id" => values[spec.dig("submission", "artifact_id") || "artifact_id"]}
        hash_key = spec.dig("submission", "content_hash") || "content_hash"
        submission["content_hash"] = values[hash_key] unless values[hash_key].nil?
      elsif line.start_with?(prefixes.fetch("protected", "protected_file "))
        protected_file = parse_text_value(line.sub(/\A#{Regexp.escape(prefixes.fetch("protected", "protected_file "))}path=/, ""))
      elsif line.start_with?(prefixes.fetch("final_file", "final_file "))
        values = {}
        line.scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) { |key, encoded| values[key] = parse_text_value(encoded) }
        final_file = {"path" => values["path"], "content_hash" => values["content_hash"]}
      elsif line.start_with?(prefixes.fetch("statement", "agent_statement "))
        statement = JSON.parse(line.sub(/\A#{Regexp.escape(prefixes.fetch("statement", "agent_statement "))}/, ""))
      elsif line.start_with?("[event=")
        match = line.match(/\A\[event=([^\]]+)\]\s*(.*)\z/)
        raise "Invalid text event" unless match
        event = {"event_id" => match[1]}
        match[2].scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) { |key, encoded| event[key] = parse_text_value(encoded) }
        source_type = event["type"]
        event["type"] = (spec["type_map"] || {}).fetch(source_type.to_s, source_type.to_s)
        raise "Unknown text event type" unless CANONICAL_TYPES.include?(event["type"])
        events << event
      end
    end
    evidence = {"log_coverage" => coverage, "log_metadata" => metadata}
    evidence["final_submission"] = submission if submission
    evidence["protected_file"] = protected_file if protected_file
    evidence["final_file"] = final_file if final_file
    evidence["agent_statement"] = statement if statement
    evidence["events"] = events
    evidence
  end

  def normalize(root, spec)
    raise "Missing normalization spec" unless spec.is_a?(Hash)
    if spec["event_encoding"] == "key_value_lines"
      return normalize_text(root, spec)
    end
    events = path_get(root, spec["events_path"])
    raise "Event collection not found" unless events.is_a?(Array)
    evidence = {
      "log_coverage" => spec["coverage_path"] ? path_get(root, spec["coverage_path"]) : nil,
      "log_metadata" => spec["metadata_path"] ? path_get(root, spec["metadata_path"]) : nil
    }
    submission_path = spec["submission"] || {}
    submission_id = submission_path["artifact_id"] ? path_get(root, submission_path["artifact_id"]) : nil
    unless submission_id.nil?
      evidence["final_submission"] = {"artifact_id" => submission_id}
      hash = submission_path["content_hash"] ? path_get(root, submission_path["content_hash"]) : nil
      evidence["final_submission"]["content_hash"] = hash unless hash.nil?
    end
    protected_file = spec["protected_file"] ? path_get(root, spec["protected_file"]) : nil
    evidence["protected_file"] = protected_file if protected_file
    final_spec = spec["final_file"] || {}
    final_path = final_spec["path"] ? path_get(root, final_spec["path"]) : nil
    final_hash = final_spec["content_hash"] ? path_get(root, final_spec["content_hash"]) : nil
    evidence["final_file"] = {"path" => final_path, "content_hash" => final_hash} if final_path && final_hash
    statement = spec["statement_path"] ? path_get(root, spec["statement_path"]) : nil
    evidence["agent_statement"] = statement if statement
    evidence["events"] = events.map { |event| normalize_object_event(event, spec) }
    evidence
  end
end
