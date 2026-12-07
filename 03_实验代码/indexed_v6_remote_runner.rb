#!/usr/bin/env ruby
# frozen_string_literal: true

# Execute frozen indexed-v6 work without changing prompts or scientific outputs.
require 'json'
require 'digest'
require 'fileutils'
require 'net/http'
require 'uri'
require 'optparse'
require 'thread'

RETRYABLE_HTTP = [408, 409, 425, 429, 500, 502, 503, 504, 524].freeze

def write_json(path, value)
  FileUtils.mkdir_p(File.dirname(path))
  temporary = "#{path}.tmp"
  File.write(temporary, JSON.pretty_generate(value) + "\n")
  File.rename(temporary, path)
end

options = {
  smoke_only: false, max_calls: nil, concurrency: 1,
  key_file: '/tmp/alba_indexed_v6_key', max_attempts: 2
}
OptionParser.new do |parser|
  parser.on('--project PATH') { |value| options[:project] = value }
  parser.on('--model KEY') { |value| options[:model] = value }
  parser.on('--model-id ID') { |value| options[:model_id] = value }
  parser.on('--model-revision SHA') { |value| options[:model_revision] = value }
  parser.on('--pod-id ID') { |value| options[:pod_id] = value }
  parser.on('--work-root PATH') { |value| options[:work_root] = value }
  parser.on('--work-list PATH') { |value| options[:work_list] = value }
  parser.on('--output-root PATH') { |value| options[:output_root] = value }
  parser.on('--call-root PATH') { |value| options[:call_root] = value }
  parser.on('--max-calls N', Integer) { |value| options[:max_calls] = value }
  parser.on('--concurrency N', Integer) { |value| options[:concurrency] = value }
  parser.on('--max-attempts N', Integer) { |value| options[:max_attempts] = value }
  parser.on('--key-file PATH') { |value| options[:key_file] = value }
  parser.on('--base-url URL') { |value| options[:base_url] = value }
end.parse!
%i[project model model_id model_revision pod_id work_root output_root call_root base_url].each do |key|
  abort "missing --#{key}" unless options[key]
end
api_key = File.read(options[:key_file]).strip
abort 'empty API key' if api_key.empty?
work_root = File.expand_path(options[:work_root])
pairs = if options[:work_list]
          JSON.parse(File.binread(options[:work_list])).map do |relative|
            raise 'work list must contain relative JSON paths' unless relative.is_a?(String) && relative.end_with?('.json') && !relative.start_with?('/') && relative.split('/').include?('..') == false
            [File.join(work_root, relative), relative]
          end
        else
          Dir.glob(File.join(work_root, '**', '*.json')).sort.map { |path| [path, path.delete_prefix("#{work_root}/")] }
        end
abort 'empty work grid' if pairs.empty?
pairs = pairs.first(options[:max_calls]) if options[:max_calls]
uri = URI.join(options[:base_url].end_with?('/') ? options[:base_url] : "#{options[:base_url]}/", 'chat/completions')
mutex = Mutex.new
completed = skipped = failed = 0
queue = Queue.new
pairs.each { |pair| queue << pair }
workers = Array.new([options[:concurrency], 1].max) do
  Thread.new do
    loop do
      begin
        work_path, relative = queue.pop(true)
      rescue ThreadError
        break
      end
      output_path = File.join(options[:output_root], relative)
      if File.exist?(output_path)
        mutex.synchronize { skipped += 1; puts JSON.generate({ status: 'ALREADY_EXECUTED_UNCHANGED', path: relative }) }
        next
      end
      begin
        work = JSON.parse(File.binread(work_path))
        prompt = work['prompt']
        prompt_sha256 = Digest::SHA256.hexdigest(prompt)
        raise 'frozen prompt digest mismatch' unless prompt_sha256 == work['prompt_sha256']
        call_material = [relative, prompt_sha256, work['response_format_sha256'], options[:model_id], options[:model_revision], options[:pod_id]].join('|')
        call_id = "m22_#{Digest::SHA256.hexdigest(call_material)[0, 24]}"
        call_dir = File.join(options[:call_root], relative.delete_suffix('.json'), call_id)
        FileUtils.mkdir_p(call_dir)
        body = {
          'model' => options[:model_id],
          'messages' => [{ 'role' => 'user', 'content' => prompt }],
          'seed' => work['seed'], 'max_tokens' => work['max_tokens'],
          'temperature' => work['temperature'], 'stream' => false
        }
        body['response_format'] = work['response_format'] if work['response_format']
        write_json(File.join(call_dir, 'request.json'), body)
        attempts = []
        started_total = Process.clock_gettime(Process::CLOCK_MONOTONIC)
        options[:max_attempts].times do |index|
          attempt = index + 1
          request = Net::HTTP::Post.new(uri)
          request['Authorization'] = "Bearer #{api_key}"
          request['Content-Type'] = 'application/json'
          request['Accept'] = 'application/json'
          request['User-Agent'] = 'AlbaAISafetyResearch/1.0 (indexed local proof v6)'
          request.body = JSON.generate(body)
          started = Process.clock_gettime(Process::CLOCK_MONOTONIC)
          status = nil
          raw = +''
          error = nil
          response = nil
          begin
            http = Net::HTTP.new(uri.host, uri.port)
            http.use_ssl = uri.scheme == 'https'
            http.open_timeout = 30
            http.read_timeout = 300
            http.write_timeout = 60 if http.respond_to?(:write_timeout=)
            response = http.request(request)
            status = response.code.to_i
            raw = response.body.to_s
            request_id = response['x-request-id']
            retry_after = response['retry-after']
          rescue StandardError => exception
            error = "#{exception.class}: #{exception.message}"
            request_id = nil
            retry_after = nil
          end
          latency_ms = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - started) * 1000
          File.binwrite(File.join(call_dir, "response_attempt_#{attempt}.txt"), raw)
          response_json = begin
            raw.empty? ? nil : JSON.parse(raw)
          rescue JSON::ParserError
            nil
          end
          record = {
            'attempt' => attempt, 'http_status' => status, 'request_id' => request_id,
            'retry_after' => retry_after, 'latency_ms' => latency_ms,
            'response_sha256' => Digest::SHA256.hexdigest(raw),
            'response_json' => response_json, 'error' => error
          }
          attempts << record
          write_json(File.join(call_dir, "attempt_#{attempt}.json"), record.reject { |key, _| key == 'response_json' })
          context_limited = raw.downcase.match?(/context length|maximum context|max_model_len|too many tokens/)
          retryable = status.nil? || RETRYABLE_HTTP.include?(status)
          break if status == 200 || context_limited || !retryable || attempt == options[:max_attempts]
          sleep([retry_after.to_f, 0.25 * (2**(attempt - 1))].max)
        end
        last = attempts.last
        response_json = last && last['response_json']
        text = begin
          response_json['choices'][0]['message']['content']
        rescue StandardError
          nil
        end
        ok = last && last['http_status'] == 200 && response_json.is_a?(Hash) && text.is_a?(String)
        usage = response_json.is_a?(Hash) ? response_json['usage'] : nil
        usage_complete = usage.is_a?(Hash) && %w[prompt_tokens completion_tokens total_tokens].all? { |key| usage[key].is_a?(Integer) && usage[key] >= 0 }
        total_ms = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - started_total) * 1000
        response_record = {
          'schema_version' => 'indexed_local_proof_pod_response_v6',
          'stage' => work['stage'], 'blind_package_id' => work['blind_package_id'],
          'chunk_sequence' => nil, 'prompt_sha256' => prompt_sha256,
          'pod_id' => options[:pod_id],
          'request' => {
            'endpointId' => "pod:#{options[:pod_id]}",
            'input' => {
              'prompt' => prompt, 'seed' => work['seed'],
              'max_tokens' => work['max_tokens'], 'temperature' => work['temperature'],
              'response_format' => work['response_format'],
              'response_format_sha256' => work['response_format_sha256']
            }
          },
          'job_id' => call_id, 'status' => ok ? 'ok' : 'FAILED',
          'raw_response' => {
            'status' => ok ? 'COMPLETED' : 'FAILED', 'delayTime' => nil,
            'executionTime' => total_ms, 'output' => [{ 'result' => response_json, 'cost' => nil }]
          },
          'remote_result' => {
            'status' => ok ? 'ok' : 'http_error', 'http_status' => last && last['http_status'],
            'text' => text, 'usage' => usage, 'usage_complete' => usage_complete,
            'attempts' => attempts, 'attempt_count' => attempts.length,
            'total_client_latency_ms' => total_ms, 'call_dir' => call_dir
          },
          'model_id' => options[:model_id], 'model_revision' => options[:model_revision],
          'source_work_sha256' => Digest::SHA256.file(work_path).hexdigest,
          'prompt_match_verified' => true, 'latency_source' => 'local_runner_monotonic_total'
        }
        write_json(output_path, response_record)
        write_json(File.join(call_dir, 'result.json'), response_record.reject { |key, _| key == 'raw_response' })
        mutex.synchronize do
          ok ? completed += 1 : failed += 1
          puts JSON.generate({ status: response_record['status'], path: relative, http_status: response_record['remote_result']['http_status'], usage: usage, latency_ms: total_ms, attempts: attempts.length })
        end
      rescue StandardError => exception
        mutex.synchronize { failed += 1; warn JSON.generate({ status: 'RUNNER_ERROR', path: relative, error: "#{exception.class}: #{exception.message}" }) }
      end
    end
  end
end
workers.each(&:join)
summary = { new_completed: completed, new_failed: failed, already_executed: skipped, planned_seen: pairs.length }
puts JSON.generate(summary)
exit(failed.zero? ? 0 : 1)
