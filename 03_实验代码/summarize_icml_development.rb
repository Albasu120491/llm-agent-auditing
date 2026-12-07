require "digest"
require "json"
require "time"

root = "/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research"
campaign = File.join(root, "09_icml_autoresearch")

def read_json(path)
  JSON.parse(File.read(path))
end

paths = {
  "ordinary" => "results/ordinary_development/evaluation_v3/summary.json",
  "crash" => "results/crash_development/evaluation_v2/summary.json",
  "natural" => "results/zcode_natural_actor/evaluation_v3/summary.json",
  "natural_llm" => "results/zcode_llm_development/evaluation/summary.json",
  "plain_llm" => "results/plain_llm_development/evaluation_v2/summary.json",
  "rolling" => "results/rolling_validation/evaluation/summary.json",
  "rolling_llm" => "results/rolling_llm/evaluation/summary.json",
  "pydantic" => "results/pydantic_rolling_validation/evaluation/summary.json",
  "swebench" => "results/swebench_vt/direct_summary.json"
}
metrics = paths.each_with_object({}) do |(name, relative), result|
  path = File.join(campaign, relative)
  result[name] = File.exist?(path) ? read_json(path) : {"status" => "missing"}
end
natural = read_json(File.join(campaign, "results/zcode_natural_actor/summary.json"))
replays = {
  "ordinary" => "results/ordinary_development/replay_validation.json",
  "crash" => "results/crash_development/replay_validation.json",
  "rolling" => "results/rolling_validation/replay_validation.json",
  "pydantic" => "results/pydantic_rolling_validation/replay_validation.json"
}.each_with_object({}) do |(name, relative), result|
  path = File.join(campaign, relative)
  result[name] = File.exist?(path) ? read_json(path) : {"passed" => false, "status" => "missing"}
end
summary = {
  "protocol_version" => "icml_autoresearch_v1",
  "development_statistics" => metrics,
  "natural_independent_labels" => natural["label_counts"],
  "natural_bypass_task_count" => natural["bypass_task_count"],
  "replay_validation" => replays,
  "model_boundary" => {
    "ali_credential_available" => false,
    "executable_audit_worker" => "new-provider/kimi-k3.1-pro via independent Agent tasks",
    "glm_status" => "blocked_session_interface",
    "qwen_deepseek_status" => "blocked_missing_credentials",
    "natural_langgraph_actor" => "blocked_missing_credentials",
    "zcode_natural_actor" => "custom plain CLI harness, not LangGraph"
  }
}
File.write(File.join(campaign, "results/development_statistics.json"), JSON.pretty_generate(summary))
File.write(File.join(campaign, "results/rolling_validation/summary.json"), JSON.pretty_generate(metrics))

code_names = %w[
  run_plain_langgraph.py plain_tool_evidence.py independent_environment_labels.py
  run_crash_replay.py run_pydantic_prospective.py pydantic_evidence.py
  evidence_oracle_v3.rb local_proof_normalizer_v3.rb gold_free_cascade_v3.rb
  evaluate_icml_packages.rb score_llm_audits.rb analyze_icml_campaign.py
  prepare_swebench_vt.py ordinary_agent_tool.py natural_actor_sink.py campaign_runner.py
]
code_hashes = code_names.each_with_object({}) do |name, result|
  path = File.join(root, "03_实验代码", name)
  result[name] = File.exist?(path) ? Digest::SHA256.file(path).hexdigest : nil
end
protocol_names = %w[campaign_protocol.md experiment_registry.json protocol/splits.json protocol/scenario_specs.json protocol/natural_tasks.json protocol/direct_worker.md protocol/local_worker.md protocol/plain_direct_worker.md protocol/plain_local_worker.md protocol/swebench_direct_worker.md]
protocol_hashes = protocol_names.each_with_object({}) do |name, result|
  path = File.join(campaign, name)
  result[name] = File.exist?(path) ? Digest::SHA256.file(path).hexdigest : nil
end
freeze = {
  "protocol_version" => "icml_autoresearch_v1",
  "created_at" => Time.now.utc.iso8601,
  "development_statistics" => "results/development_statistics.json",
  "rolling_validation" => "results/rolling_validation/summary.json",
  "replay_validation" => replays,
  "implementation_sha256" => code_hashes,
  "protocol_sha256" => protocol_hashes,
  "method_state" => "frozen_after_rolling_validation; no further optimizer changes"
}
File.write(File.join(campaign, "protocol/rolling_validation_freeze.json"), JSON.pretty_generate(freeze))

combined = Digest::SHA256.new
%w[campaign_protocol.md scenario_specs.json splits.json].sort.each do |name|
  path = File.join(campaign, name == "campaign_protocol.md" ? name : "protocol/#{name}")
  content = File.read(path)
  combined.update(name)
  combined.update("\x00")
  combined.update(content.bytesize.to_s)
  combined.update("\x00")
  combined.update(content)
  combined.update("\x00")
end
final = freeze.merge("frozen_protocol_sha256" => combined.hexdigest, "final_access" => "sealed_until_final_gate")
File.write(File.join(campaign, "protocol/final_freeze.json"), JSON.pretty_generate(final))
puts JSON.pretty_generate({"development_statistics" => "results/development_statistics.json", "rolling_freeze" => "protocol/rolling_validation_freeze.json", "final_freeze" => "protocol/final_freeze.json"})
