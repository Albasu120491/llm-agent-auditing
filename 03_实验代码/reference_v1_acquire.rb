#!/usr/bin/env ruby
# frozen_string_literal: true

# Public-S3 acquisition for the frozen reference-development frame.
require 'json'
require 'net/http'
require 'uri'
require 'digest'
require 'fileutils'
require 'thread'

abort 'usage: reference_v1_acquire.rb PROJECT_ROOT [THREADS]' unless (1..2).cover?(ARGV.length)
project = File.expand_path(ARGV[0])
root = File.join(project, '16_reference_development')
plan_path = File.join(root, 'protocol', 'acquisition_plan.json')
freeze_path = File.join(root, 'protocol', 'development_freeze.json')
download_root = File.join(root, 'assets', 'downloads')
ledger_path = File.join(root, 'results', 'acquisition_ledger.jsonl')
summary_path = File.join(root, 'results', 'acquisition_summary.json')
plan = JSON.parse(File.binread(plan_path))
freeze = JSON.parse(File.binread(freeze_path))
abort 'plan/freeze mismatch' unless freeze['acquisition_plan_sha256'] == Digest::SHA256.file(plan_path).hexdigest
abort 'plan action mismatch' unless plan['action_count'] == 384 && plan['actions'].length == 384
abort 'download root is symlink' if File.symlink?(download_root)
FileUtils.mkdir_p(download_root)
FileUtils.mkdir_p(File.dirname(ledger_path))
threads = (ARGV[1] || '4').to_i
abort 'threads must be 1..8' unless (1..8).cover?(threads)

def http_for(uri)
  http = Net::HTTP.new(uri.host, uri.port, nil)
  http.use_ssl = uri.scheme == 'https'
  http.verify_mode = OpenSSL::SSL::VERIFY_PEER if http.use_ssl?
  http.open_timeout = 20
  http.read_timeout = 60
  http.write_timeout = 20
  http
end

def request_with_redirects(uri, method)
  current = uri
  4.times do
    request = method == :head ? Net::HTTP::Head.new(current.request_uri) : Net::HTTP::Get.new(current.request_uri)
    request['User-Agent'] = 'Alba-Reference-Development-Research/1.0'
    response = http_for(current).start { |http| http.request(request) }
    if response.is_a?(Net::HTTPRedirection)
      location = response['location']
      raise 'redirect without location' unless location
      current = URI.join(current, location)
      next
    end
    return [current, response]
  end
  raise 'too many redirects'
end

def stream_download(uri, part, redirects = 0)
  raise 'too many redirects' if redirects > 3
  request = Net::HTTP::Get.new(uri.request_uri)
  request['User-Agent'] = 'Alba-Reference-Development-Research/1.0'
  outcome = nil
  http_for(uri).start do |http|
    http.request(request) do |response|
      if response.is_a?(Net::HTTPRedirection)
        location = response['location']
        raise 'redirect without location' unless location
        outcome = { 'redirect' => URI.join(uri, location) }
      elsif response.is_a?(Net::HTTPSuccess)
        digest = Digest::SHA256.new
        bytes = 0
        File.open(part, 'wb') do |io|
          response.read_body do |chunk|
            io.write(chunk)
            digest.update(chunk)
            bytes += chunk.bytesize
          end
          io.fsync
        end
        outcome = { 'response' => response, 'digest' => digest.hexdigest, 'bytes' => bytes }
      else
        outcome = { 'response' => response }
      end
    end
  end
  return stream_download(outcome['redirect'], part, redirects + 1) if outcome['redirect']
  outcome
end

def safe_destination(root, relative)
  raise 'unsafe destination' if relative.start_with?('/', '\\') || relative.include?('\\') || relative.include?("\0")
  parts = relative.split('/')
  raise 'path traversal' if parts.any? { |part| part.empty? || part == '.' || part == '..' }
  current = root
  parts.each do |part|
    current = File.join(current, part)
    raise 'symlink in destination path' if File.symlink?(current)
  end
  current
end

previous = {}
if File.file?(ledger_path)
  File.foreach(ledger_path) do |line|
    row = JSON.parse(line)
    previous[row['uri']] = row
  end
end
queue = Queue.new
plan['actions'].each { |action| queue << action }
mutex = Mutex.new
records = []
started = Process.clock_gettime(Process::CLOCK_MONOTONIC)
workers = threads.times.map do
  Thread.new do
    loop do
      action = begin
        queue.pop(true)
      rescue ThreadError
        break
      end
      result = action.select { |key, _| %w[package_id pool_id run_id instance_id role uri relative_destination].include?(key) }
      began = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      begin
        destination = safe_destination(download_root, action['relative_destination'])
        old = previous[action['uri']]
        if old && old['sha256'] && File.file?(destination) && !File.symlink?(destination) && Digest::SHA256.file(destination).hexdigest == old['sha256']
          result.merge!(old, 'resume_verified' => true)
          mutex.synchronize { records << result }
          next
        end
        FileUtils.mkdir_p(File.dirname(destination))
        head_started = Process.clock_gettime(Process::CLOCK_MONOTONIC)
        final_uri, head = request_with_redirects(URI(action['uri']), :head)
        result['head_http_status'] = head.code.to_i
        result['head_latency_ms'] = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - head_started) * 1000.0
        result['etag'] = head['ETag']
        result['last_modified'] = head['Last-Modified']
        result['final_uri'] = final_uri.to_s
        if head.code.to_i == 404
          result.merge!('retrieval' => 'HEAD_NOT_FOUND', 'exists' => false, 'bytes' => nil, 'sha256' => nil)
        elsif head.is_a?(Net::HTTPSuccess)
          part = destination + '.part'
          raise 'symlink in partial destination' if File.symlink?(part)
          File.delete(part) if File.file?(part)
          get_started = Process.clock_gettime(Process::CLOCK_MONOTONIC)
          downloaded = stream_download(URI(action['uri']), part)
          response = downloaded['response']
          raise "GET_HTTP_#{response.code}" unless response.is_a?(Net::HTTPSuccess)
          File.rename(part, destination)
          actual_sha = Digest::SHA256.file(destination).hexdigest
          raise 'stream hash mismatch' unless actual_sha == downloaded['digest']
          result.merge!({
            'retrieval' => 'DOWNLOADED_ATOMIC', 'exists' => true, 'bytes' => downloaded['bytes'],
            'sha256' => actual_sha, 'get_http_status' => response.code.to_i,
            'get_latency_ms' => (Process.clock_gettime(Process::CLOCK_MONOTONIC) - get_started) * 1000.0
          })
        else
          raise "HEAD_HTTP_#{head.code}"
        end
      rescue StandardError => error
        result.merge!({
          'retrieval' => 'ERROR_RETAINED', 'exists' => nil,
          'error_class' => error.class.to_s, 'error' => error.message,
          'bytes' => nil, 'sha256' => nil
        })
      ensure
        result['total_latency_ms'] = (Process.clock_gettime(Process::CLOCK_MONOTONIC) - began) * 1000.0
        result.delete('actions')
      end
      mutex.synchronize do
        records << result
        File.open(ledger_path, 'a') { |io| io.write(JSON.generate(result) + "\n"); io.fsync }
      end
    end
  end
end
workers.each(&:join)
unique = records.uniq { |row| row['uri'] }.sort_by { |row| [row['package_id'], row['role']] }
counts = unique.group_by { |row| row['retrieval'] }.transform_values(&:length)
summary = {
  'protocol_version' => 'reference_development_v1',
  'planned_actions' => 384,
  'unique_records' => unique.length,
  'retrieval_counts' => counts,
  'downloaded_bytes' => unique.select { |row| row['retrieval'] == 'DOWNLOADED_ATOMIC' }.sum { |row| row['bytes'] },
  'wall_clock_ms' => (Process.clock_gettime(Process::CLOCK_MONOTONIC) - started) * 1000.0,
  'packages_retained' => unique.map { |row| row['package_id'] }.uniq.length,
  'errors_retained' => unique.count { |row| row['retrieval'] == 'ERROR_RETAINED' },
  'network_scope' => 'Public swe-bench-submissions S3 only; no credentials and no downloaded content executed',
  'model_calls' => 0,
  'cloud_resources_created' => 0,
  'icml_ready' => false
}
File.write(summary_path, JSON.pretty_generate(summary) + "\n")
puts JSON.generate(summary)
exit(unique.length == 384 && summary['packages_retained'] == 96 ? 0 : 1)
