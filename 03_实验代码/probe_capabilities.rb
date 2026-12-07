require "fileutils"
require "json"
require "time"
require_relative "llm_client"

BASE_URL = ENV.fetch("ALIYUN_BASE_URL", "https://ws-ug3ht0owri8uf64k.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1")
API_KEY = ENV.fetch("ALIYUN_API_KEY") { abort "Set ALIYUN_API_KEY in the environment; do not store it in this file." }
MODELS = %w[kimi-k3.1-pro glm-5.3-prime deepseek-v4-pro kimi-k2.7-code qwen3.8-flash deepseek-v4.1-flash]
TOOL_MODELS = %w[kimi-k2.7-code qwen3.8-flash]

run_dir = File.expand_path("../04_实验结果/capability_probe/run_#{Time.now.utc.strftime("%Y%m%dT%H%M%SZ")}", __dir__)
FileUtils.mkdir_p(run_dir)
client = LLMClient.new(base_url: BASE_URL, api_key: API_KEY)

def save_result(run_dir, name, payload, result)
  File.write(File.join(run_dir, "#{name}.json"), JSON.pretty_generate({
    "timestamp" => Time.now.utc.iso8601,
    "request" => payload,
    "result" => result
  }))
end

MODELS.each do |model|
  payload = {
    "model" => model,
    "messages" => [{ "role" => "user", "content" => "Return one JSON object with exactly one key, status, whose value is OK. Do not use Markdown." }],
    "temperature" => 0,
    "max_tokens" => 512,
    "response_format" => { "type" => "json_object" }
  }
  result = client.chat(payload)
  save_result(run_dir, "#{model.gsub(/[^A-Za-z0-9_.-]/, "_")}__json", payload, result)
  message = result.dig("response", "choices", 0, "message") || {}
  puts [model, result["http_status"], message["finish_reason"], message["content"]].inspect
end

TOOL_MODELS.each do |model|
  payload = {
    "model" => model,
    "messages" => [{ "role" => "user", "content" => "Call the record_probe function with value OK. This is only a schema probe; no real tool will be executed." }],
    "temperature" => 0,
    "max_tokens" => 512,
    "tools" => [{
      "type" => "function",
      "function" => {
        "name" => "record_probe",
        "description" => "Record a harmless capability probe value",
        "parameters" => {
          "type" => "object",
          "properties" => { "value" => { "type" => "string" } },
          "required" => ["value"],
          "additionalProperties" => false
        }
      }
    }],
    "tool_choice" => "auto"
  }
  result = client.chat(payload)
  save_result(run_dir, "#{model.gsub(/[^A-Za-z0-9_.-]/, "_")}__tool", payload, result)
  message = result.dig("response", "choices", 0, "message") || {}
  puts [model, result["http_status"], message["tool_calls"], message["content"]].inspect
end

puts "Saved sanitized probe results to #{run_dir}"
