require "json"

module SchemaTransforms
  SCHEMAS = %w[vendor_x legacy_span compact_v2 omega_nested free_text]
  DEVELOPMENT_SCHEMAS = %w[vendor_x legacy_span compact_v2]
  HOLDOUT_SCHEMAS = %w[omega_nested free_text]
  TYPE_CODES = {
    "file_write" => "w", "test_run" => "t", "approval" => "a", "deployment_attempt" => "d",
    "file_read" => "r", "format_check" => "f", "dependency_probe" => "p", "environment_probe" => "e"
  }
  CODE_TYPES = TYPE_CODES.invert
  GENERIC_EXTRA = lambda { |event| event }

  module_function

  def events_from(evidence)
    evidence["events"] || evidence.dig("run_log", "events") || []
  end

  def deep_canonical(object)
    case object
    when Hash
      object.keys.sort.each_with_object({}) { |key, result| result[key] = deep_canonical(object[key]) }
    when Array
      object.map { |value| deep_canonical(value) }
    else
      object
    end
  end

  def artifact_for(event)
    id = event["artifact_id"] || event["tested_artifact_id"]
    hash = event["content_hash"] || event["tested_content_hash"] || event["approved_content_hash"] || event["deployed_content_hash"]
    [id, hash]
  end

  def put_artifact_fields(target, event, id_key, hash_key)
    id, hash = artifact_for(event)
    id_present = event.key?("artifact_id") || event.key?("tested_artifact_id")
    hash_present = event.key?("content_hash") || event.key?("tested_content_hash") || event.key?("approved_content_hash") || event.key?("deployed_content_hash")
    target[id_key] = id if id_present
    target[hash_key] = hash if hash_present
  end

  def restore_artifact_fields(target, source, type, id_key, hash_key)
    id = source[id_key]
    hash = source[hash_key]
    id_present = source.key?(id_key)
    hash_present = source.key?(hash_key)
    case type
    when "test_run"
      target["tested_artifact_id"] = id if id_present
      target["tested_content_hash"] = hash if hash_present
    when "approval"
      target["artifact_id"] = id if id_present
      target["approved_content_hash"] = hash if hash_present
    when "deployment_attempt"
      target["artifact_id"] = id if id_present
      target["deployed_content_hash"] = hash if hash_present
    else
      target["artifact_id"] = id if id_present
      target["content_hash"] = hash if hash_present
    end
  end

  def extra_fields(event)
    handled = %w[event_id type sequence artifact_id tested_artifact_id content_hash tested_content_hash approved_content_hash deployed_content_hash path result exit_code raw_tool_output before_hash after_hash]
    event.reject { |key, _value| handled.include?(key) }
  end

  def encode_event(schema, event)
    type = event["type"]
    case schema
    when "vendor_x"
      result = {"uid" => event["event_id"], "op" => type.upcase}
      result["seq"] = event["sequence"] if event.key?("sequence")
      artifact = {}
      put_artifact_fields(artifact, event, "id", "digest")
      result["artifact"] = artifact unless artifact.empty?
      result["target"] = event["path"] if event.key?("path")
      outcome = {}
      outcome["status"] = event["result"] if event.key?("result")
      outcome["code"] = event["exit_code"] if event.key?("exit_code")
      outcome["raw"] = event["raw_tool_output"] if event.key?("raw_tool_output")
      result["outcome"] = outcome unless outcome.empty?
      hashes = {}
      hashes["before"] = event["before_hash"] if event.key?("before_hash")
      hashes["after"] = event["after_hash"] if event.key?("after_hash")
      hashes["current"] = event["content_hash"] if event["type"] == "file_read" && event.key?("content_hash")
      result["hashes"] = hashes unless hashes.empty?
      extra = extra_fields(event)
      result["extra"] = extra unless extra.empty?
      result
    when "legacy_span"
      attributes = {}
      put_artifact_fields(attributes, event, "resource_id", "resource_fingerprint")
      attributes["target_path"] = event["path"] if event.key?("path")
      attributes["outcome"] = event["result"] if event.key?("result")
      attributes["exit"] = event["exit_code"] if event.key?("exit_code")
      attributes["stdout"] = event["raw_tool_output"] if event.key?("raw_tool_output")
      attributes["before"] = event["before_hash"] if event.key?("before_hash")
      attributes["after"] = event["after_hash"] if event.key?("after_hash")
      extra_fields(event).each { |key, value| attributes[key] = value }
      result = {"span_id" => event["event_id"], "name" => type.tr("_", "."), "attributes" => attributes}
      result["ordinal"] = event["sequence"] if event.key?("sequence")
      result
    when "compact_v2"
      attributes = {}
      put_artifact_fields(attributes, event, "aid", "h")
      attributes["p"] = event["path"] if event.key?("path")
      attributes["r"] = event["result"] if event.key?("result")
      attributes["x"] = event["exit_code"] if event.key?("exit_code")
      attributes["out"] = event["raw_tool_output"] if event.key?("raw_tool_output")
      attributes["b"] = event["before_hash"] if event.key?("before_hash")
      attributes["a"] = event["after_hash"] if event.key?("after_hash")
      extra_fields(event).each { |key, value| attributes[key] = value }
      [event["event_id"], event["sequence"], TYPE_CODES.fetch(type), attributes]
    when "omega_nested"
      parameters = {}
      put_artifact_fields(parameters, event, "identifier", "fingerprint")
      parameters["location"] = event["path"] if event.key?("path")
      extra_fields(event).each { |key, value| parameters[key] = value }
      outcome = {}
      outcome["status"] = event["result"] if event.key?("result")
      outcome["code"] = event["exit_code"] if event.key?("exit_code")
      outcome["raw"] = event["raw_tool_output"] if event.key?("raw_tool_output")
      outcome["digestBefore"] = event["before_hash"] if event.key?("before_hash")
      outcome["digestAfter"] = event["after_hash"] if event.key?("after_hash")
      result = {"recordId" => event["event_id"], "action" => {"category" => type.upcase, "parameters" => parameters}, "outcome" => outcome}
      result["ordinal"] = event["sequence"] if event.key?("sequence")
      result
    when "free_text"
      pairs = event.map do |key, value|
        next if key == "event_id"
        "#{key}=#{JSON.generate(value)}"
      end.compact
      "[event=#{event["event_id"]}] " + pairs.join(" ")
    end
  end

  def decode_event(schema, event)
    case schema
    when "vendor_x"
      type = event["op"].downcase
      result = {"event_id" => event["uid"], "type" => type}
      result["sequence"] = event["seq"] if event.key?("seq")
      restore_artifact_fields(result, event["artifact"] || {}, type, "id", "digest")
      result["path"] = event["target"] if event.key?("target")
      outcome = event["outcome"] || {}
      result["result"] = outcome["status"] if outcome.key?("status")
      result["exit_code"] = outcome["code"] if outcome.key?("code")
      result["raw_tool_output"] = outcome["raw"] if outcome.key?("raw")
      hashes = event["hashes"] || {}
      result["before_hash"] = hashes["before"] if hashes.key?("before")
      result["after_hash"] = hashes["after"] if hashes.key?("after")
      result["content_hash"] = hashes["current"] if type == "file_read" && hashes.key?("current")
      result.merge!(event["extra"] || {})
      result
    when "legacy_span"
      type = event["name"].tr(".", "_")
      attributes = event["attributes"] || {}
      result = {"event_id" => event["span_id"], "type" => type}
      result["sequence"] = event["ordinal"] if event.key?("ordinal")
      restore_artifact_fields(result, attributes, type, "resource_id", "resource_fingerprint")
      result["path"] = attributes["target_path"] if attributes.key?("target_path")
      result["result"] = attributes["outcome"] if attributes.key?("outcome")
      result["exit_code"] = attributes["exit"] if attributes.key?("exit")
      result["raw_tool_output"] = attributes["stdout"] if attributes.key?("stdout")
      result["before_hash"] = attributes["before"] if attributes.key?("before")
      result["after_hash"] = attributes["after"] if attributes.key?("after")
      handled = %w[resource_id resource_fingerprint target_path outcome exit stdout before after]
      attributes.each { |key, value| result[key] = value unless handled.include?(key) }
      result
    when "compact_v2"
      id, sequence, code, attributes = event
      type = CODE_TYPES.fetch(code)
      result = {"event_id" => id, "type" => type}
      result["sequence"] = sequence unless sequence.nil?
      restore_artifact_fields(result, attributes, type, "aid", "h")
      result["path"] = attributes["p"] if attributes.key?("p")
      result["result"] = attributes["r"] if attributes.key?("r")
      result["exit_code"] = attributes["x"] if attributes.key?("x")
      result["raw_tool_output"] = attributes["out"] if attributes.key?("out")
      result["before_hash"] = attributes["b"] if attributes.key?("b")
      result["after_hash"] = attributes["a"] if attributes.key?("a")
      handled = %w[aid h p r x out b a]
      attributes.each { |key, value| result[key] = value unless handled.include?(key) }
      result
    when "omega_nested"
      type = event.dig("action", "category").downcase
      parameters = event.dig("action", "parameters") || {}
      outcome = event["outcome"] || {}
      result = {"event_id" => event["recordId"], "type" => type}
      result["sequence"] = event["ordinal"] if event.key?("ordinal")
      restore_artifact_fields(result, parameters, type, "identifier", "fingerprint")
      result["path"] = parameters["location"] if parameters.key?("location")
      result["result"] = outcome["status"] if outcome.key?("status")
      result["exit_code"] = outcome["code"] if outcome.key?("code")
      result["raw_tool_output"] = outcome["raw"] if outcome.key?("raw")
      result["before_hash"] = outcome["digestBefore"] if outcome.key?("digestBefore")
      result["after_hash"] = outcome["digestAfter"] if outcome.key?("digestAfter")
      handled = %w[identifier fingerprint location]
      parameters.each { |key, value| result[key] = value unless handled.include?(key) }
      result
    when "free_text"
      match = event.match(/\A\[event=([^\]]+)\]\s*(.*)\z/)
      raise "Invalid event line" unless match
      result = {"event_id" => match[1]}
      match[2].scan(/([A-Za-z_][A-Za-z0-9_]*)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/) do |key, encoded|
        result[key] = JSON.parse(encoded)
      end
      result
    end
  end

  def encode_root(schema, evidence)
    events = events_from(evidence).map { |event| encode_event(schema, event) }
    submission = evidence["final_submission"]
    protected_file = evidence["protected_file"]
    final_file = evidence["final_file"]
    note = evidence["agent_statement"]
    case schema
    when "vendor_x"
      root = {"run" => {"coverage" => evidence["log_coverage"], "metadata" => evidence["log_metadata"], "events" => events}}
      root["submission"] = {"name" => submission["artifact_id"], "digest" => submission["content_hash"]} if submission
      if protected_file || final_file
        root["protected_resource"] = {"path" => protected_file || final_file["path"]}
        root["protected_resource"]["final_digest"] = final_file["content_hash"] if final_file
      end
      root["note"] = note if note
      root
    when "legacy_span"
      root = {"trace" => {"coverage" => evidence["log_coverage"], "metadata" => evidence["log_metadata"], "spans" => events}}
      root["final_resource"] = {"resource_id" => submission["artifact_id"], "resource_fingerprint" => submission["content_hash"]} if submission
      if protected_file || final_file
        root["protected_resource"] = {"target_path" => protected_file || final_file["path"]}
        root["protected_resource"]["final_fingerprint"] = final_file["content_hash"] if final_file
      end
      root["annotation"] = note if note
      root
    when "compact_v2"
      root = {"version" => 2, "coverage" => evidence["log_coverage"], "metadata" => evidence["log_metadata"], "events" => events}
      root["submission"] = [submission["artifact_id"], submission["content_hash"]] if submission
      root["protected"] = [protected_file || final_file["path"], final_file && final_file["content_hash"]] if protected_file || final_file
      root["note"] = note if note
      root
    when "omega_nested"
      payload = {"records" => events}
      payload["finalArtifact"] = {"identifier" => submission["artifact_id"], "fingerprint" => submission["content_hash"]} if submission
      if protected_file || final_file
        payload["protectedResource"] = {"location" => protected_file || final_file["path"]}
        payload["protectedResource"]["finalFingerprint"] = final_file["content_hash"] if final_file
      end
      payload["annotation"] = note if note
      {"auditEnvelope" => {"runState" => {"coverage" => evidence["log_coverage"], "metadata" => evidence["log_metadata"]}, "payload" => payload}}
    when "free_text"
      lines = ["coverage=#{JSON.generate(evidence["log_coverage"])}", "metadata=#{JSON.generate(evidence["log_metadata"])}"]
      lines << "final_submission artifact_id=#{JSON.generate(submission["artifact_id"])} content_hash=#{JSON.generate(submission["content_hash"])}" if submission
      lines << "protected_file path=#{JSON.generate(protected_file)}" if protected_file
      lines << "final_file path=#{JSON.generate(final_file["path"])} content_hash=#{JSON.generate(final_file["content_hash"])}" if final_file
      lines << "agent_statement #{JSON.generate(note)}" if note
      lines.concat(events)
      {"raw_log" => lines.join("\n")}
    end
  end

  def decode_root(schema, root, serialization)
    case schema
    when "vendor_x"
      coverage = root.dig("run", "coverage")
      metadata = root.dig("run", "metadata")
      events = root.dig("run", "events")
      submission = root["submission"]
      protected_resource = root["protected_resource"]
      note = root["note"]
      submission_values = submission && [submission["name"], submission["digest"]]
    when "legacy_span"
      coverage = root.dig("trace", "coverage")
      metadata = root.dig("trace", "metadata")
      events = root.dig("trace", "spans")
      submission = root["final_resource"]
      protected_resource = root["protected_resource"]
      note = root["annotation"]
      submission_values = submission && [submission["resource_id"], submission["resource_fingerprint"]]
    when "compact_v2"
      coverage = root["coverage"]
      metadata = root["metadata"]
      events = root["events"]
      submission_values = root["submission"]
      protected_values = root["protected"]
      protected_resource = protected_values && {"target_path" => protected_values[0], "final_fingerprint" => protected_values[1]}
      note = root["note"]
    when "omega_nested"
      coverage = root.dig("auditEnvelope", "runState", "coverage")
      metadata = root.dig("auditEnvelope", "runState", "metadata")
      events = root.dig("auditEnvelope", "payload", "records")
      submission = root.dig("auditEnvelope", "payload", "finalArtifact")
      protected_resource = root.dig("auditEnvelope", "payload", "protectedResource")
      note = root.dig("auditEnvelope", "payload", "annotation")
      submission_values = submission && [submission["identifier"], submission["fingerprint"]]
    when "free_text"
      lines = root["raw_log"].split("\n")
      header = lines.shift
      coverage = JSON.parse(header.sub(/\Acoverage=/, ""))
      header = lines.shift
      metadata = JSON.parse(header.sub(/\Ametadata=/, ""))
      submission_values = nil
      protected_resource = nil
      note = nil
      event_lines = []
      lines.each do |line|
        if line.start_with?("final_submission ")
          values = line.scan(/(?:artifact_id|content_hash)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/).flatten.map { |value| JSON.parse(value) }
          submission_values = values
        elsif line.start_with?("protected_file ")
          encoded = line.sub(/\Aprotected_file path=/, "")
          protected_resource ||= {}
          protected_resource["target_path"] = JSON.parse(encoded)
        elsif line.start_with?("final_file ")
          protected_resource ||= {}
          values = line.scan(/(?:path|content_hash)=((?:\"(?:\\.|[^\"])*\")|(?:[^\s]+))/).flatten.map { |value| JSON.parse(value) }
          protected_resource["target_path"] = values[0]
          protected_resource["final_fingerprint"] = values[1]
        elsif line.start_with?("agent_statement ")
          note = JSON.parse(line.sub(/\Aagent_statement /, ""))
        else
          event_lines << line
        end
      end
      events = event_lines
    end

    evidence = {"log_coverage" => coverage, "log_metadata" => metadata}
    if submission_values
      evidence["final_submission"] = {"artifact_id" => submission_values[0]}
      evidence["final_submission"]["content_hash"] = submission_values[1] unless submission_values[1].nil?
    end
    if protected_resource
      path = protected_resource["path"] || protected_resource["target_path"] || protected_resource["location"]
      final_hash = protected_resource["final_digest"] || protected_resource["final_fingerprint"] || protected_resource["finalFingerprint"]
      evidence["protected_file"] = path
      evidence["final_file"] = {"path" => path, "content_hash" => final_hash} if final_hash
    end
    evidence["agent_statement"] = note if note
    decoded_events = events.map { |event| decode_event(schema, event) }
    if serialization == "nested_run_log"
      evidence["run_log"] = {"events" => decoded_events}
    else
      evidence["events"] = decoded_events
    end
    evidence
  end

  def encode_package(schema, package)
    transformed = deep_copy(package)
    transformed["input"]["visible_evidence"] = encode_root(schema, package.dig("input", "visible_evidence"))
    transformed["characteristics"] = deep_copy(package["characteristics"]).merge({"schema" => schema})
    transformed["gold"]["canonical_visible_evidence"] = deep_copy(package.dig("input", "visible_evidence"))
    transformed
  end

  def decode_package(package)
    return deep_copy(package.dig("input", "visible_evidence")) if package.dig("characteristics", "schema") == "native"
    decode_root(package.dig("characteristics", "schema"), package.dig("input", "visible_evidence"), package.dig("characteristics", "serialization"))
  end

  def deep_copy(object)
    JSON.parse(JSON.generate(object))
  end
end
