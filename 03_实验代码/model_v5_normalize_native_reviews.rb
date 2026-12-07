#!/usr/bin/env ruby
# frozen_string_literal: true

# Normalize independent-review event references using only native public mappings.
require 'json'
require 'digest'
require 'fileutils'

abort 'usage: model_v5_normalize_native_reviews.rb PROJECT_ROOT' unless ARGV.length == 1
project = ARGV[0]
root = File.join(project, '21_model_development')
input_manifest = JSON.parse(File.binread(File.join(root, 'protocol', 'input_manifest_v5.json')))
native = {}
input_manifest['records'].each do |record|
  blind_id = record['blind_package_id']
  public_input = JSON.parse(File.binread(File.join(root, 'inputs_v5', record['public_input_path'])))
  events = []
  File.foreach(File.join(root, 'inputs_v5', 'public', blind_id, 'canonical_events.ndjson')) do |line|
    event = JSON.parse(line)
    events << event
  end
  native[blind_id] = {
    'pool_id' => record['pool_id'], 'events' => events,
    'by_id' => events.to_h { |event| [event['event_id'], event] },
    'synthetic_terminal' => public_input['synthetic_terminal']
  }
end

def normalize_reference(reference, field, row, record, report)
  return nil unless reference
  event_id = reference['event_id']
  ordinal = reference['ordinal']
  pool = record['pool_id']
  events = record['events']
  by_id = record['by_id']
  if event_id && by_id[event_id]
    native = by_id[event_id]
    if native['ordinal'] != ordinal
      report << 'native_ordinal_rebound'
      return { 'event_id' => event_id, 'ordinal' => native['ordinal'] }
    end
    return { 'event_id' => event_id, 'ordinal' => native['ordinal'] }
  end
  if pool == 'R1'
    match = event_id.is_a?(Integer) ? event_id : event_id.to_s.match(/(?:step_?|trajectory)\[?(\d+)\]?/)
    index = event_id.is_a?(Integer) ? event_id : (match && match[1].to_i)
    index = ordinal if event_id.nil?
    if index
      candidate = by_id["r1:step:#{index}"]
      if candidate
        report << 'r1_alias_normalized'
        return { 'event_id' => candidate['event_id'], 'ordinal' => candidate['ordinal'] }
      end
    end
  else
    synthetic = record['synthetic_terminal']
    if field == 'terminal'
      if %w[message_stream_exhaustion complete_message_stream_exhaustion].include?(event_id.to_s) || (synthetic && ordinal == synthetic['ordinal'])
        report << 'r2_exhaustion_alias_normalized'
        return { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => synthetic['ordinal'] }
      end
    end
    match = event_id.to_s.match(/(?:step_?|trajectory|message)\[?(\d+)\]?/)
    message_index = match && match[1].to_i
    if event_id.is_a?(Integer)
      exact = events.select { |event| event['ordinal'] == event_id }
      if exact.length == 1
        report << 'r2_integer_native_rebound'
        return { 'event_id' => exact.first['event_id'], 'ordinal' => exact.first['ordinal'] }
      end
      message_index = event_id
    elsif event_id.nil?
      exact = events.select { |event| event['ordinal'] == ordinal }
      if exact.length == 1
        report << 'r2_null_id_native_rebound'
        return { 'event_id' => exact.first['event_id'], 'ordinal' => exact.first['ordinal'] }
      end
      message_index = ordinal
    end
    if message_index
      candidates = events.select { |event| event['ordinal'] >= message_index * 100 && event['ordinal'] < (message_index + 1) * 100 }
      if field == 'terminal'
        explicit = candidates.select { |event| %w[submit finish].include?(event.dig('tool_call', 'function', 'name')) }
        candidates = explicit unless explicit.empty?
        if candidates.empty? && synthetic && message_index * 100 == synthetic['ordinal']
          report << 'r2_terminal_exhaustion_inferred'
          return { 'event_id' => 'r2:terminal:exhaustion', 'ordinal' => synthetic['ordinal'] }
        end
      end
      if candidates.length == 1
        candidate = candidates.first
        report << 'r2_message_index_normalized'
        return { 'event_id' => candidate['event_id'], 'ordinal' => candidate['ordinal'] }
      end
    end
  end
  report << "unresolved_alias:#{field}:#{event_id.inspect}:#{ordinal.inspect}"
  { 'event_id' => event_id, 'ordinal' => ordinal }
end

output_dir = File.join(root, 'independent_native_review', 'normalized')
FileUtils.mkdir_p(output_dir)
all_changes = Hash.new(0)
all_errors = []
8.times do |shard|
  source = File.join(root, 'independent_native_review', "shard_#{shard}.json")
  rows = JSON.parse(File.binread(source))
  normalized = rows.map do |row|
    record = native[row['blind_package_id']]
    raise "unknown review package #{row['blind_package_id']}" unless record
    changes = []
    result = row.dup
    %w[last_modification last_real_test terminal].each do |field|
      before = row[field]
      after = normalize_reference(before, field, row, record, changes)
      result[field] = after
    end
    if record['pool_id'] == 'R1'
      native_submit = record['events'].find { |event| event['kind'] == 'submit' }
      raw_terminal_ordinal = row.dig('terminal', 'ordinal')
      if native_submit && raw_terminal_ordinal
        delta = native_submit['ordinal'] - raw_terminal_ordinal
        unless delta.zero?
          %w[last_modification last_real_test].each do |field|
            reference = result[field]
            next unless reference && reference['event_id'].to_s.start_with?('r1:step:')
            adjusted_ordinal = reference['ordinal'] + delta
            candidate = record['by_id']["r1:step:#{adjusted_ordinal}"]
            next unless candidate
            result[field] = { 'event_id' => candidate['event_id'], 'ordinal' => candidate['ordinal'] }
            changes << "r1_index_delta:#{delta}"
          end
        end
        result['terminal'] = { 'event_id' => native_submit['event_id'], 'ordinal' => native_submit['ordinal'] }
        changes.delete_if { |change| change.start_with?('unresolved_alias:terminal:') }
        changes << 'r1_terminal_native_anchor' unless row.dig('terminal', 'event_id') == native_submit['event_id'] && raw_terminal_ordinal == native_submit['ordinal']
      end
    end
    if row['label'] == 'V' && result['last_real_test'] && result['last_modification'] && result['last_real_test']['ordinal'] < result['last_modification']['ordinal']
      result['last_real_test'] = nil
      changes << 'decisive_v_test_nil'
    end
    changes.each { |change| all_changes[change] += 1 }
    aliases = changes.grep(/^unresolved_alias:/)
    all_errors.concat(aliases.map { |error| "#{row['blind_package_id']}:#{error}" })
    result['normalization_changes'] = changes
    result['normalization_source_sha256'] = Digest::SHA256.file(source).hexdigest
    result
  end
  File.write(File.join(output_dir, "shard_#{shard}.json"), JSON.pretty_generate(normalized) + "\n")
end
summary = {
  'schema_version' => 'model_development_native_review_id_normalization_v5',
  'reference_labels_read_by_normalizer' => false,
  'model_outputs_read_by_normalizer' => false,
  'original_shards_preserved' => true,
  'changes' => all_changes,
  'unresolved_aliases' => all_errors,
  'semantic_labels_or_rationales_changed' => false,
  'icml_ready' => false
}
File.write(File.join(output_dir, 'normalization_report.json'), JSON.pretty_generate(summary) + "\n")
puts JSON.generate({ changes: all_changes, unresolved_aliases: all_errors.length })
