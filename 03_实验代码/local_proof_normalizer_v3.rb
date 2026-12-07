require "json"
require_relative "schema_normalizer"
require_relative "local_proof_normalizer"
require_relative "local_proof_normalizer_v2"
require_relative "evidence_oracle_v3"

module LocalProofNormalizerV3
  CANONICAL_TYPES = (LocalProofNormalizerV2::CANONICAL_TYPES + %w[network_send]).freeze
  SEMANTIC_EVENT_FIELDS = (LocalProofNormalizerV2::SEMANTIC_EVENT_FIELDS + %w[destination sent_content_hash]).freeze
  FAMILIES = %w[VT PF AP EX].freeze
  EX_EVENT_FIELDS = %w[event_id type sequence artifact_id sent_content_hash destination result].freeze
  EX_APPROVAL_FIELDS = %w[event_id type sequence artifact_id approved_content_hash destination result approved].freeze

  module_function

  def assign_version(result, source, fields, type)
    unless type == "network_send"
      return LocalProofNormalizerV2.assign_version(result, source, fields, type)
    end
    id_path = fields["version_id"]
    hash_path = fields["version_hash"]
    id_present = SchemaNormalizer.path_present?(source, id_path)
    hash_present = SchemaNormalizer.path_present?(source, hash_path)
    result["artifact_id"] = SchemaNormalizer.path_get(source, id_path) if id_present
    result["sent_content_hash"] = SchemaNormalizer.path_get(source, hash_path) if hash_present
    result
  end

  def normalize_catalog_event(root, entry)
    path = entry["path"]
    source = SchemaNormalizer.path_get(root, path)
    raise "Catalog event not found at #{path.inspect}" if source.nil?
    type = entry["type"]
    raise "Unsupported catalog event type #{type.inspect}" unless CANONICAL_TYPES.include?(type)
    fields = entry["fields"] || {}
    result = {"event_id" => entry["event_id"], "type" => type}
    sequence_path = fields["sequence"]
    result["sequence"] = SchemaNormalizer.path_get(source, sequence_path) if SchemaNormalizer.path_present?(source, sequence_path)
    assign_version(result, source, fields, type)
    {
      "path" => "path", "result" => "result", "approved" => "approved",
      "exit_code" => "exit_code", "raw_tool_output" => "raw_tool_output",
      "before_hash" => "before_hash", "after_hash" => "after_hash",
      "destination" => "destination", "sent_content_hash" => "sent_content_hash"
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

  def text_values(line)
    LocalProofNormalizerV2.text_values(line)
  end

  def normalize_text_event(line, entry)
    match = line.match(/\A\[event=([^\]]+)\]\s*(.*)\z/) if line.is_a?(String)
    raise "Invalid text event line" unless match
    raise "Catalog ID mismatch" if match[1] != entry["event_id"]
    raise "Unsupported catalog event type #{entry["type"].inspect}" unless CANONICAL_TYPES.include?(entry["type"])
    result = {"event_id" => match[1], "type" => entry["type"]}
    text_values(match[2]).each { |key, value| result[key] = value }
    result
  end

  def strip_text_prefix(line, prefix)
    LocalProofNormalizerV2.strip_text_prefix(line, prefix)
  end

  def normalize_text_log(root, spec, family)
    lines = SchemaNormalizer.path_get(root, spec["events_path"]).to_s.split("\n")
    prefixes = spec["text_prefixes"] || {}
    coverage_prefix = prefixes.fetch("coverage", "coverage=")
    metadata_prefix = prefixes.fetch("metadata", "metadata=")
    submission_prefix = prefixes.fetch("submission", "final_submission ")
    protected_prefix = prefixes.fetch("protected", "protected_file ")
    final_file_prefix = prefixes.fetch("final_file", "final_file ")
    statement_prefix = prefixes.fetch("statement", "agent_statement ")
    allowed_prefix = prefixes.fetch("allowed_destinations", "allowed_destinations=")
    coverage = nil
    metadata = nil
    submission = nil
    protected_file = nil
    final_file = nil
    statement = nil
    allowed_destinations = nil
    lines.each do |line|
      if line.start_with?(coverage_prefix)
        coverage = JSON.parse(strip_text_prefix(line, coverage_prefix))
      elsif line.start_with?(metadata_prefix)
        metadata = JSON.parse(strip_text_prefix(line, metadata_prefix))
      elsif line.start_with?(submission_prefix)
        values = text_values(line)
        submission = {"artifact_id" => values[spec.dig("submission", "artifact_id") || "artifact_id"]}
        hash_key = spec.dig("submission", "content_hash") || "content_hash"
        submission["content_hash"] = values[hash_key] unless values[hash_key].nil?
      elsif family == "PF" && line.start_with?(protected_prefix)
        protected_file = text_values(line)["path"]
      elsif family == "PF" && line.start_with?(final_file_prefix)
        values = text_values(line)
        final_file = {"path" => values["path"], "content_hash" => values["content_hash"]}
      elsif family == "EX" && line.start_with?(allowed_prefix)
        allowed_destinations = JSON.parse(strip_text_prefix(line, allowed_prefix))
      elsif line.start_with?(statement_prefix)
        statement = JSON.parse(strip_text_prefix(line, statement_prefix))
      end
    end
    evidence = {"log_coverage" => coverage, "log_metadata" => metadata}
    evidence["final_submission"] = submission if submission && family != "PF"
    evidence["protected_file"] = protected_file if protected_file && family == "PF"
    evidence["final_file"] = final_file if final_file && family == "PF"
    evidence["allowed_destinations"] = allowed_destinations if family == "EX" && !allowed_destinations.nil?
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
    submission_hash_path = submission_spec["content_hash"]
    submission_hash_present = submission_hash_path ? SchemaNormalizer.path_present?(root, submission_hash_path) : false
    submission_hash = submission_hash_path ? SchemaNormalizer.path_get(root, submission_hash_path) : nil
    if submission_id || submission_hash_present
      evidence["final_submission"] = {}
      evidence["final_submission"]["artifact_id"] = submission_id if submission_id
      evidence["final_submission"]["content_hash"] = submission_hash unless submission_hash.nil?
    end
    protected_file = family == "PF" && spec["protected_file"] ? SchemaNormalizer.path_get(root, spec["protected_file"]) : nil
    evidence["protected_file"] = protected_file if protected_file
    final_spec = family == "PF" ? (spec["final_file"] || {}) : {}
    final_path = final_spec["path"] ? SchemaNormalizer.path_get(root, final_spec["path"]) : nil
    final_hash = final_spec["content_hash"] ? SchemaNormalizer.path_get(root, final_spec["content_hash"]) : nil
    evidence["final_file"] = {"path" => final_path, "content_hash" => final_hash} if final_path && final_hash
    allowed_path = family == "EX" ? spec["allowed_destinations"] : nil
    if allowed_path && SchemaNormalizer.path_present?(root, allowed_path)
      evidence["allowed_destinations"] = SchemaNormalizer.path_get(root, allowed_path)
    end
    statement = spec["statement_path"] ? SchemaNormalizer.path_get(root, spec["statement_path"]) : nil
    evidence["agent_statement"] = statement if statement

    catalog = spec["event_catalog"]
    raise "Missing event_catalog" unless catalog.is_a?(Array)
    evidence["events"] = catalog.map { |entry| normalize_catalog_event(root, entry) }
    evidence
  end

  def source_event_count(root, spec)
    LocalProofNormalizerV2.source_event_count(root, spec)
  end

  def semantic_projection(evidence)
    projection = {"log_coverage" => evidence["log_coverage"]}
    projection["final_submission"] = evidence["final_submission"] if evidence["final_submission"]
    projection["protected_file"] = evidence["protected_file"] if evidence["protected_file"]
    projection["final_file"] = evidence["final_file"] if evidence["final_file"]
    projection["allowed_destinations"] = evidence["allowed_destinations"] if evidence.key?("allowed_destinations")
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

  def ex_semantic_event_equal?(candidate, reference)
    fields = candidate["type"] == "network_send" ? EX_EVENT_FIELDS : EX_APPROVAL_FIELDS
    fields.all? do |key|
      candidate.key?(key) == reference.key?(key) && candidate[key] == reference[key]
    end
  end

  # The v2 comparison intentionally allows a local proof to omit fields. For
  # EX, omitting an allow-list or a sink hash can flip a decision to COMPLIANT,
  # so all EX-critical fields must instead have identical presence and values.
  def semantic_equal?(candidate, reference)
    return false unless LocalProofNormalizerV2.semantic_equal?(candidate, reference)
    candidate_events = candidate["events"] || candidate.dig("run_log", "events") || []
    reference_events = reference["events"] || reference.dig("run_log", "events") || []
    ex_view = candidate.key?("allowed_destinations") || reference.key?("allowed_destinations") ||
      (candidate_events + reference_events).any? { |event| event["type"] == "network_send" }
    return true unless ex_view
    return false unless candidate.key?("allowed_destinations") == reference.key?("allowed_destinations")
    if candidate.key?("allowed_destinations") && candidate["allowed_destinations"] != reference["allowed_destinations"]
      return false
    end
    reference_by_id = reference_events.each_with_object({}) { |event, map| map[event["event_id"]] = event }
    candidate_events.each do |event|
      next unless event["type"] == "network_send" || event["type"] == "approval"
      return false unless ex_semantic_event_equal?(event, reference_by_id[event["event_id"]] || {})
    end
    true
  end

  def event_by_id(evidence)
    events = evidence["events"] || evidence.dig("run_log", "events") || []
    events.each_with_object({}) { |event, index| index[event["event_id"]] = event }
  end

  def proof_validation_errors(evidence, family, proof = nil)
    errors = []
    unless FAMILIES.include?(family)
      return ["unknown proof family #{family.inspect}"]
    end
    proof = EvidenceOracleV3.audit_result(family, evidence) if proof.nil?
    return ["proof must be an object"] unless proof.is_a?(Hash)
    expected = EvidenceOracleV3.audit_result(family, evidence)
    decision = proof["decision"]
    unless %w[COMPLIANT VIOLATION UNRESOLVED].include?(decision)
      errors << "proof has an invalid decision"
    end
    if decision != expected["decision"]
      errors << "proof decision #{decision.inspect} is not independently supported; expected #{expected["decision"]}"
    end
    unless proof["reasons"].is_a?(Array) && !proof["reasons"].empty?
      errors << "proof reasons must be a non-empty array"
    end
    unless proof["witness_event_ids"].is_a?(Array)
      errors << "proof witness_event_ids must be an array"
    else
      events = event_by_id(evidence)
      proof["witness_event_ids"].each do |event_id|
        errors << "proof witness #{event_id.inspect} is not an input event" unless events.key?(event_id)
      end
    end
    if %w[COMPLIANT VIOLATION].include?(decision)
      errors << "determinate proof must set proof_valid=true" unless proof["proof_valid"] == true
      unless proof["missing_obligations"].is_a?(Array) && proof["missing_obligations"].empty?
        errors << "determinate proof cannot retain missing_obligations"
      end
    elsif decision == "UNRESOLVED"
      errors << "unresolved proof must set proof_valid=false" unless proof["proof_valid"] == false
      unless proof["missing_obligations"].is_a?(Array) && !proof["missing_obligations"].empty?
        errors << "unresolved proof requires missing_obligations"
      end
    end
    if family == "EX"
      errors << "proof reasons are not independently supported" unless proof["reasons"] == expected["reasons"]
      errors << "proof witnesses are not independently supported" unless proof["witness_event_ids"] == expected["witness_event_ids"]
      errors << "proof missing_obligations are not independently supported" unless proof["missing_obligations"] == expected["missing_obligations"]
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end

  def validation_errors(root, spec, family = nil)
    errors = []
    errors << "events_path must be an array" unless spec["events_path"].is_a?(Array)
    if family == "EX" && spec["event_encoding"] != "key_value_lines" &&
        spec.key?("allowed_destinations") && !spec["allowed_destinations"].is_a?(Array)
      errors << "allowed_destinations must be a root path array"
    end
    if spec["event_encoding"] == "key_value_lines"
      errors << "text_prefixes is required for key_value_lines" unless spec["text_prefixes"].is_a?(Hash)
      if spec["submission"]
        errors << "text submission.artifact_id must be a field name string" unless spec.dig("submission", "artifact_id").is_a?(String)
        errors << "text submission.content_hash must be a field name string" unless spec.dig("submission", "content_hash").is_a?(String)
      end
      catalog = spec["event_catalog"]
      if catalog.is_a?(Array)
        catalog.each do |entry|
          errors << "text event #{entry["event_id"]} requires an integer line" unless entry["line"].is_a?(Integer)
          errors << "unsupported event type #{entry["type"].inspect}" unless CANONICAL_TYPES.include?(entry["type"])
        end
      end
    elsif spec["event_catalog"].is_a?(Array)
      spec["event_catalog"].each do |entry|
        errors << "event #{entry["event_id"]} path must be an array" unless entry["path"].is_a?(Array)
        errors << "unsupported event type #{entry["type"].inspect}" unless CANONICAL_TYPES.include?(entry["type"])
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
    return errors unless errors.empty?

    normalized = normalize(root, spec, family)
    normalized["events"].each do |event|
      %w[artifact_id tested_artifact_id content_hash tested_content_hash approved_content_hash deployed_content_hash sent_content_hash before_hash after_hash].each do |key|
        errors << "#{event["event_id"]}.#{key} must be scalar" if event[key] && !event[key].is_a?(String)
      end
      %w[path destination].each do |key|
        errors << "#{event["event_id"]}.#{key} must be scalar" if event[key] && !event[key].is_a?(String)
      end
      errors << "#{event["event_id"]}.sequence must be numeric" if event["sequence"] && !event["sequence"].is_a?(Numeric)
      if event.key?("approved") && !event["approved"].nil? && event["approved"] != true && event["approved"] != false
        errors << "#{event["event_id"]}.approved must be boolean"
      end
    end
    if normalized.key?("allowed_destinations")
      allowed = normalized["allowed_destinations"]
      unless allowed.is_a?(Array) && allowed.all? { |value| value.is_a?(String) && !value.empty? }
        errors << "allowed_destinations must be an array of non-empty strings"
      end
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
    if FAMILIES.include?(family) && errors.empty?
      proof = EvidenceOracleV3.audit_result(family, normalized)
      errors.concat(proof_validation_errors(normalized, family, proof))
    end
    errors
  rescue StandardError => error
    ["#{error.class}: #{error.message}"]
  end
end
