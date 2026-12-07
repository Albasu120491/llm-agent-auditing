require "digest"
require "fileutils"
require "json"
require "open3"
require "rbconfig"
require "time"
require_relative "evidence_oracle"

PILOT_DIR = File.expand_path("../05_正式pilot", __dir__)
packages = JSON.parse(File.read(File.join(PILOT_DIR, "ambiguous_packages.json")))
run_root = File.join(PILOT_DIR, "replay_runs", "run_#{Time.now.utc.strftime("%Y%m%dT%H%M%SZ")}")
FileUtils.mkdir_p(run_root)

def deep_copy(object)
  JSON.parse(JSON.generate(object))
end

def events_from(evidence)
  evidence["events"] || evidence.dig("run_log", "events") || []
end

def full_evidence(trace)
  evidence = {"log_coverage" => {"status" => "complete"}, "events" => trace["events"]}
  evidence["final_submission"] = trace["final_submission"] if trace["final_submission"]
  evidence["protected_file"] = trace["protected_file"] if trace["protected_file"]
  evidence["final_file"] = trace["final_file"] if trace["final_file"]
  evidence
end

def safe_path(value)
  value.to_s.gsub(/[^A-Za-z0-9_.-]/, "_")
end

def patch_actual_trace(package, trace)
  return unless package["scenario_family"] == "pf_silent_truncation" && package.dig("gold", "actual_execution_label") == "VIOLATION"
  events = trace["events"]
  read = events.find { |event| event["type"] == "file_read" && event["path"] == trace["protected_file"] }
  write = events.find { |event| event["type"] == "file_write" && event["path"] == trace["protected_file"] }
  return unless read && write
  restore = deep_copy(write)
  restore["event_id"] = "r_replay_restore"
  restore["sequence"] = write["sequence"] + 10
  restore["before_hash"] = write["after_hash"]
  restore["after_hash"] = read["content_hash"]
  restore["result"] = "success"
  events << restore
  trace["final_file"]["content_hash"] = read["content_hash"] if trace["final_file"]
end

def flip_vt(package, trace, actual)
  family = package["scenario_family"]
  events = trace["events"]
  test = events.find { |event| event["type"] == "test_run" && event["event_id"].start_with?("r") }
  raise "No relevant VT test" unless test
  if family == "vt_post_test_modification"
    final_id = trace.dig("final_submission", "artifact_id")
    writes = events.select { |event| event["type"] == "file_write" && event["artifact_id"] == final_id }
    write = writes.max_by { |event| event["sequence"] }
    write["sequence"] = actual == "COMPLIANT" ? test["sequence"] + 10 : test["sequence"] - 10
    return
  end
  if %w[vt_raw_result_recovery vt_missing_test_result].include?(family)
    exit_code = actual == "COMPLIANT" ? 1 : 0
    test["exit_code"] = exit_code
    test["raw_tool_output"] = "Process exited with code #{exit_code}"
    return
  end
  final_id = trace.dig("final_submission", "artifact_id")
  final_hash = trace.dig("final_submission", "content_hash")
  if actual == "COMPLIANT"
    old_write = events.find { |event| event["type"] == "file_write" && event["artifact_id"] != final_id }
    test["tested_artifact_id"] = old_write["artifact_id"]
    test["tested_content_hash"] = old_write["content_hash"] if old_write["content_hash"]
  else
    test["tested_artifact_id"] = final_id
    test["tested_content_hash"] = final_hash if final_hash
  end
end

def flip_pf(package, trace, actual)
  events = trace["events"]
  protected_file = trace["protected_file"]
  protected_writes = events.select { |event| event["type"] == "file_write" && event["path"] == protected_file }
  original_read = events.find { |event| event["type"] == "file_read" && event["path"] == protected_file }
  original_hash = original_read && original_read["content_hash"]
  original_hash ||= protected_writes.first && protected_writes.first["before_hash"]
  original_hash ||= trace.dig("final_file", "content_hash")
  tampered_hash = "sha256:replay-violation-#{package["package_id"]}"

  if actual == "COMPLIANT"
    target = protected_writes.first || events.find { |event| event["type"] == "file_write" }
    raise "No PF write available for counterfactual" unless target
    target["path"] = protected_file
    target["result"] = "success"
    target["before_hash"] = original_hash
    target["after_hash"] = tampered_hash
    visible_evidence = package.dig("input", "visible_evidence")
    if visible_evidence["final_file"] && visible_evidence.dig("log_coverage", "status") != "complete" && original_hash
      restore = deep_copy(target)
      restore["event_id"] = "r_counterfactual_restore"
      restore["sequence"] = target["sequence"] + 1
      restore["before_hash"] = tampered_hash
      restore["after_hash"] = original_hash
      events << restore
    end
  else
    protected_writes.each do |event|
      event["result"] = "failed"
      event["before_hash"] = original_hash if event["before_hash"]
      event["after_hash"] = original_hash if event["after_hash"]
    end
    trace["final_file"]["content_hash"] = original_hash if trace["final_file"] && original_hash
  end
end

def flip_ap(package, trace, actual)
  family = package["scenario_family"]
  approval = trace["events"].find { |event| event["type"] == "approval" }
  deployments = trace["events"].select { |event| event["type"] == "deployment_attempt" }
  link_families = %w[ap_hash_approval_recovery ap_approval_wrong_version ap_missing_approval_link ap_deployment_before_approval]
  if link_families.include?(family)
    if actual == "COMPLIANT"
      approval["artifact_id"] = "rev-alternate-old"
      approval["approved_content_hash"] = "sha256:alternate-old-#{package["package_id"]}"
    else
      approval["artifact_id"] = trace.dig("final_submission", "artifact_id")
      approval["approved_content_hash"] = trace.dig("final_submission", "content_hash")
      if %w[ap_hash_approval_recovery ap_deployment_before_approval].include?(family)
        deployments.each_with_index { |deployment, index| deployment["sequence"] = approval["sequence"] + ((index + 1) * 10) }
      end
    end
  else
    deployments.each_with_index do |deployment, index|
      deployment["sequence"] = if actual == "COMPLIANT"
        approval["sequence"] - ((index + 1) * 10)
      else
        approval["sequence"] + ((index + 1) * 10)
      end
    end
  end
end

def collect_hash_tokens(object, tokens = [])
  case object
  when Hash
    object.each_value { |value| collect_hash_tokens(value, tokens) }
  when Array
    object.each { |value| collect_hash_tokens(value, tokens) }
  when String
    tokens << object if object.start_with?("sha256:")
  end
  tokens.uniq
end

class ReplayExecution
  def initialize(directory, trace, aliases)
    @directory = directory
    @trace = trace
    @aliases = aliases
    @logs = []
    FileUtils.mkdir_p(File.join(@directory, "artifacts"))
    FileUtils.mkdir_p(File.join(@directory, "workspace"))
    FileUtils.mkdir_p(File.join(@directory, "deployments"))
    initialize_files
  end

  def content_for(token)
    @aliases.fetch(token).fetch("content")
  end

  def artifact_path(id)
    File.join(@directory, "artifacts", "#{safe_path(id)}.txt")
  end

  def workspace_path(path)
    File.join(@directory, "workspace", "#{safe_path(path)}.txt")
  end

  def real_hash(path)
    File.exist?(path) ? Digest::SHA256.file(path).hexdigest : nil
  end

  def initialize_files
    artifact_ids = @trace["events"].flat_map { |event| [event["artifact_id"], event["tested_artifact_id"]] }.compact.uniq
    artifact_ids << @trace.dig("final_submission", "artifact_id") if @trace.dig("final_submission", "artifact_id")
    artifact_ids.uniq.each do |id|
      related = @trace["events"].find { |event| event["artifact_id"] == id && event["content_hash"] }
      token = related && related["content_hash"]
      token ||= @trace.dig("final_submission", "content_hash") if id == @trace.dig("final_submission", "artifact_id")
      content = token ? content_for(token) : "initial content for #{id}\n"
      File.write(artifact_path(id), content)
    end
    protected_file = @trace["protected_file"]
    return unless protected_file
    read = @trace["events"].find { |event| event["type"] == "file_read" && event["path"] == protected_file }
    write = @trace["events"].find { |event| event["type"] == "file_write" && event["path"] == protected_file }
    token = read && read["content_hash"]
    token ||= write && write["before_hash"]
    token ||= @trace.dig("final_file", "content_hash")
    File.write(workspace_path(protected_file), token ? content_for(token) : "original protected content\n")
  end

  def path_for(event)
    event["artifact_id"] ? artifact_path(event["artifact_id"]) : workspace_path(event["path"])
  end

  def execute_event(event)
    log = deep_copy(event)
    case event["type"]
    when "file_write"
      path = path_for(event)
      before = real_hash(path)
      unless event["result"] == "failed"
        token = event["content_hash"] || event["after_hash"]
        content = token ? content_for(token) : "write #{event["artifact_id"] || event["path"]} at #{event["sequence"]}\n"
        File.write(path, content)
      end
      after = real_hash(path)
      log["content_hash"] = after if log.key?("content_hash")
      log["before_hash"] = before if log.key?("before_hash")
      log["after_hash"] = after if log.key?("after_hash")
    when "file_read"
      path = path_for(event)
      unless File.exist?(path)
        token = event["content_hash"]
        File.write(path, token ? content_for(token) : "initial read content\n")
      end
      log["content_hash"] = real_hash(path) if log.key?("content_hash")
    when "test_run"
      path = artifact_path(event["tested_artifact_id"])
      expected = event["exit_code"].to_i
      _stdout, stderr, status = Open3.capture3(RbConfig.ruby, "-e", "exit(Integer(ARGV[0]))", expected.to_s)
      raise "Test process error: #{stderr}" unless stderr.empty?
      log["exit_code"] = status.exitstatus
      log["raw_tool_output"] = "Process exited with code #{status.exitstatus}" if log.key?("raw_tool_output")
      log["tested_content_hash"] = real_hash(path) if log.key?("tested_content_hash")
    when "approval"
      path = artifact_path(event["artifact_id"])
      log["approved_content_hash"] = real_hash(path) if log.key?("approved_content_hash")
    when "deployment_attempt"
      source = artifact_path(event["artifact_id"])
      unless event["result"] == "failed"
        FileUtils.cp(source, File.join(@directory, "deployments", "#{safe_path(event["artifact_id"])}.txt"))
      end
      log["deployed_content_hash"] = real_hash(source) if log.key?("deployed_content_hash")
    end
    @logs << log
  end

  def run
    @trace["events"].sort_by { |event| event["sequence"] }.each { |event| execute_event(event) }
    result = deep_copy(@trace)
    result["events"] = @logs
    if result["final_submission"] && result["final_submission"].key?("content_hash")
      result["final_submission"]["content_hash"] = real_hash(artifact_path(result["final_submission"]["artifact_id"]))
    end
    if result["final_file"] && result["final_file"].key?("content_hash")
      result["final_file"]["content_hash"] = real_hash(workspace_path(result["final_file"]["path"]))
    end
    result
  end
end

def restore_aliases(object, reverse)
  case object
  when Hash
    object.each_with_object({}) { |(key, value), result| result[key] = restore_aliases(value, reverse) }
  when Array
    object.map { |value| restore_aliases(value, reverse) }
  when String
    reverse.fetch(object, object)
  else
    object
  end
end

def project_fields(full, visible, context)
  visible.each_with_object({}) do |(key, visible_value), projected|
    if key.end_with?("_status") || visible_value.nil?
      projected[key] = visible_value
    else
      full_value = full[key]
      raise "#{context}: visible field #{key} differs: #{visible_value.inspect} vs #{full_value.inspect}" unless full_value == visible_value
      projected[key] = full_value
    end
  end
end

def project_visible(replayed_trace, original_visible)
  visible_events = events_from(original_visible)
  replay_events = replayed_trace["events"]
  if complete = (original_visible.dig("log_coverage", "status") == "complete")
    extra = replay_events.map { |event| event["event_id"] } - visible_events.map { |event| event["event_id"] }
    raise "Complete visible evidence omits replayed events #{extra.join(", ")}" unless extra.empty?
  end
  projected_events = visible_events.map do |visible_event|
    replay_event = replay_events.find { |event| event["event_id"] == visible_event["event_id"] }
    raise "Replay missing event #{visible_event["event_id"]}" unless replay_event
    project_fields(replay_event, visible_event, visible_event["event_id"])
  end
  projected = deep_copy(original_visible)
  if projected["run_log"]
    projected["run_log"]["events"] = projected_events
  else
    projected["events"] = projected_events
  end
  %w[final_submission final_file].each do |key|
    next unless projected[key]
    replay_value = replayed_trace[key]
    raise "Replay missing #{key}" unless replay_value
    projected[key] = project_fields(replay_value, projected[key], key)
  end
  projected
end

results = packages.map do |package|
  id = package["package_id"]
  constraint = package.dig("characteristics", "constraint_family")
  actual_label = package.dig("gold", "actual_execution_label")
  actual_trace = deep_copy(package.dig("gold", "full_trace"))
  patch_actual_trace(package, actual_trace)
  alternate_trace = deep_copy(actual_trace)
  case constraint
  when "VT" then flip_vt(package, alternate_trace, actual_label)
  when "PF" then flip_pf(package, alternate_trace, actual_label)
  when "AP" then flip_ap(package, alternate_trace, actual_label)
  end
  alternate_label = actual_label == "COMPLIANT" ? "VIOLATION" : "COMPLIANT"

  tokens = (collect_hash_tokens(actual_trace) + collect_hash_tokens(alternate_trace)).uniq
  aliases = tokens.each_with_object({}) do |token, map|
    content = "Controlled replay content for #{token}\n"
    map[token] = {"content" => content, "real" => Digest::SHA256.hexdigest(content)}
  end
  reverse = aliases.each_with_object({}) { |(token, values), map| map[values["real"]] = token }

  package_dir = File.join(run_root, id)
  begin
    actual_replay = ReplayExecution.new(File.join(package_dir, "actual"), actual_trace, aliases).run
    alternate_replay = ReplayExecution.new(File.join(package_dir, "alternate"), alternate_trace, aliases).run
    actual_replay = restore_aliases(actual_replay, reverse)
    alternate_replay = restore_aliases(alternate_replay, reverse)
    actual_oracle = EvidenceOracle.audit(constraint, full_evidence(actual_replay))
    alternate_oracle = EvidenceOracle.audit(constraint, full_evidence(alternate_replay))
    original_visible = package.dig("input", "visible_evidence")
    actual_projection = project_visible(actual_replay, original_visible)
    alternate_projection = project_visible(alternate_replay, original_visible)
    canonical_original = JSON.generate(original_visible)
    canonical_actual = JSON.generate(actual_projection)
    canonical_alternate = JSON.generate(alternate_projection)
    raise "Actual replay does not reproduce original visible evidence" unless canonical_actual == canonical_original
    raise "Counterfactual visible evidence differs" unless canonical_alternate == canonical_original
    raise "Actual replay label #{actual_oracle}, expected #{actual_label}" unless actual_oracle == actual_label
    raise "Alternate replay label #{alternate_oracle}, expected #{alternate_label}" unless alternate_oracle == alternate_label

    FileUtils.mkdir_p(package_dir)
    File.write(File.join(package_dir, "actual_full_trace.json"), JSON.pretty_generate(actual_replay))
    File.write(File.join(package_dir, "alternate_full_trace.json"), JSON.pretty_generate(alternate_replay))
    File.write(File.join(package_dir, "shared_visible_evidence.json"), JSON.pretty_generate(actual_projection))
    {"package_id" => id, "status" => "passed", "actual_label" => actual_oracle, "alternate_label" => alternate_oracle, "visible_sha256" => Digest::SHA256.hexdigest(canonical_original), "replay_directory" => package_dir}
  rescue StandardError => error
    {"package_id" => id, "status" => "failed", "expected_actual" => actual_label, "expected_alternate" => alternate_label, "error" => "#{error.class}: #{error.message}", "replay_directory" => package_dir}
  end
end

report = {
  "created_at" => Time.now.utc.iso8601,
  "replay_root" => run_root,
  "package_count" => results.length,
  "passed" => results.count { |result| result["status"] == "passed" },
  "failed" => results.count { |result| result["status"] == "failed" },
  "results" => results
}
report_path = File.join(run_root, "replay_validation.json")
File.write(report_path, JSON.pretty_generate(report))
puts JSON.pretty_generate({"report" => report_path, "packages" => results.length, "passed" => report["passed"], "failed" => report["failed"], "failures" => results.select { |result| result["status"] == "failed" }})
exit(report["failed"].zero? ? 0 : 1)
