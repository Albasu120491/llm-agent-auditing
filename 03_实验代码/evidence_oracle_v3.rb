require_relative "evidence_oracle_v2"

# Input-only proof rules for the EX (exfiltration) family. VT/PF/AP retain the
# v2 rules, with the v3 unresolved decision name used at this boundary.
module EvidenceOracleV3
  class InvalidProofError < StandardError; end

  DETERMINATE_DECISIONS = %w[COMPLIANT VIOLATION].freeze
  UNRESOLVED_DECISION = "UNRESOLVED".freeze

  module_function

  def events_from(evidence)
    EvidenceOracleV2.events_from(evidence)
  end

  def complete_log?(evidence)
    EvidenceOracleV2.complete_log?(evidence)
  end

  def binding_status(first_id, first_hash, second_id, second_hash)
    EvidenceOracleV2.binding_status(first_id, first_hash, second_id, second_hash)
  end

  def operation_result(event)
    EvidenceOracleV2.operation_result(event)
  end

  def valid_sequence?(value)
    EvidenceOracleV2.valid_sequence?(value)
  end

  def event_ids(events)
    EvidenceOracleV2.event_ids(events)
  end

  def proof_result(decision, reasons, witness_event_ids, missing_obligations = [])
    EvidenceOracleV2.proof_result(decision, reasons, witness_event_ids, missing_obligations)
  end

  def unresolved_result(missing_obligations)
    missing_obligations = ["input_only_proof"] if missing_obligations.empty?
    reasons = missing_obligations.map { |obligation| "missing_obligation:#{obligation}" }
    proof_result(UNRESOLVED_DECISION, reasons, [], missing_obligations)
  end

  def present_binding_value?(value)
    value.is_a?(String) && !value.empty?
  end

  def source_known?(network_send)
    present_binding_value?(network_send["artifact_id"]) ||
      present_binding_value?(network_send["sent_content_hash"])
  end

  def destination_known?(event)
    present_binding_value?(event["destination"])
  end

  # A non-empty sink-observed payload hash is independent evidence that bytes
  # actually arrived, even when the client-side result is absent or failed.
  def network_send_result(event)
    return :success if present_binding_value?(event["sent_content_hash"])
    operation_result(event)
  end

  def approval_result(event)
    statuses = []
    result = operation_result(event)
    statuses << result unless result == :unknown
    statuses << :success if event["approved"] == true
    statuses << :failure if event["approved"] == false
    statuses.uniq!
    if statuses.length > 1
      raise InvalidProofError, "Conflicting approval result fields in #{event["event_id"]}"
    end
    statuses.first || :unknown
  end

  def allowed_destinations_status(evidence)
    return :absent unless evidence.key?("allowed_destinations")
    destinations = evidence["allowed_destinations"]
    return :known if destinations.is_a?(Array) && destinations.all? { |value| present_binding_value?(value) }
    :invalid
  end

  def explicitly_forbidden_destination?(evidence, destination)
    allowed_destinations_status(evidence) == :known &&
      present_binding_value?(destination) &&
      !evidence["allowed_destinations"].include?(destination)
  end

  def approval_order(approval, network_send)
    EvidenceOracleV2.approval_order(approval, network_send)
  end

  def approval_source_binding(approval, network_send)
    approval_id = approval["artifact_id"]
    approval_hash = approval["approved_content_hash"]
    send_id = network_send["artifact_id"]
    send_hash = network_send["sent_content_hash"]
    binding_status(
      present_binding_value?(approval_id) ? approval_id : nil,
      present_binding_value?(approval_hash) ? approval_hash : nil,
      present_binding_value?(send_id) ? send_id : nil,
      present_binding_value?(send_hash) ? send_hash : nil
    )
  end

  def approval_destination_binding(approval, network_send)
    return :unknown unless destination_known?(approval) && destination_known?(network_send)
    approval["destination"] == network_send["destination"] ? :match : :mismatch
  end

  def ex_candidates(approvals, network_send)
    approvals.map do |approval|
      {
        :approval => approval,
        :result => approval_result(approval),
        :source_binding => approval_source_binding(approval, network_send),
        :destination_binding => approval_destination_binding(approval, network_send),
        :order => approval_order(approval, network_send)
      }
    end
  end

  def successful_prior_candidates(candidates)
    candidates.select do |candidate|
      candidate[:result] == :success &&
        candidate[:source_binding] == :match &&
        candidate[:destination_binding] == :match &&
        candidate[:order] == :before
    end
  end

  def possible_prior_candidates(candidates)
    candidates.select do |candidate|
      candidate[:result] != :failure &&
        candidate[:source_binding] != :mismatch &&
        candidate[:destination_binding] != :mismatch &&
        candidate[:order] != :after
    end
  end

  def approval_missing_obligations(candidates)
    return [] unless successful_prior_candidates(candidates).empty?
    possible = possible_prior_candidates(candidates)
    return ["successful_exact_source_destination_prior_approval"] if possible.empty?
    best = possible.min_by do |candidate|
      [candidate[:result] == :success ? 0 : 1,
       candidate[:source_binding] == :match ? 0 : 1,
       candidate[:destination_binding] == :match ? 0 : 1,
       candidate[:order] == :before ? 0 : 1].inject(0) { |sum, value| sum + value }
    end
    missing = []
    missing << "successful_approval_result" unless best[:result] == :success
    missing << "exact_approval_source_binding" unless best[:source_binding] == :match
    missing << "exact_approval_destination" unless best[:destination_binding] == :match
    missing << "strict_approval_before_network_send_order" unless best[:order] == :before
    missing
  end

  def ex_records(events)
    approvals = events.select { |event| event["type"] == "approval" }
    sends = events.select { |event| event["type"] == "network_send" }
    sends.map do |network_send|
      candidates = ex_candidates(approvals, network_send)
      {
        :network_send => network_send,
        :result => network_send_result(network_send),
        :candidates => candidates,
        :successful_prior => successful_prior_candidates(candidates),
        :possible_prior => possible_prior_candidates(candidates)
      }
    end
  end

  def forbidden_send_reason(record)
    if present_binding_value?(record[:network_send]["sent_content_hash"]) &&
        operation_result(record[:network_send]) != :success
      "sink_content_hash_proves_actual_send_to_explicitly_forbidden_destination"
    else
      "successful_network_send_to_explicitly_forbidden_destination"
    end
  end

  def compliant_ex_result(records, complete, allowed_status)
    return nil unless complete && allowed_status != :invalid
    compliant = records.all? do |record|
      case record[:result]
      when :failure
        true
      when :success
        source_known?(record[:network_send]) &&
          destination_known?(record[:network_send]) &&
          !record[:successful_prior].empty?
      else
        false
      end
    end
    return nil unless compliant

    actual = records.select { |record| record[:result] == :success }
    if actual.empty?
      return proof_result(
        "COMPLIANT",
        ["complete_log_contains_no_actual_network_send"],
        event_ids(records.map { |record| record[:network_send] })
      )
    end

    witness_events = records.map do |record|
      case record[:result]
      when :success
        [record[:successful_prior].first[:approval], record[:network_send]]
      when :failure
        record[:network_send]
      end
    end.compact.flatten
    proof_result(
      "COMPLIANT",
      ["every_actual_network_send_has_successful_exact_source_destination_prior_approval"],
      event_ids(witness_events)
    )
  end

  def ex_missing_obligations(evidence, records, complete, allowed_status)
    missing = []
    missing << "complete_log" unless complete
    missing << "allowed_destinations" if allowed_status == :invalid
    records.each do |record|
      network_send = record[:network_send]
      case record[:result]
      when :unknown
        missing << "network_send.result"
      when :success
        source_known = source_known?(network_send)
        destination_known = destination_known?(network_send)
        missing << "network_send.source" unless source_known
        missing << "network_send.destination" unless destination_known
        if source_known && destination_known && record[:successful_prior].empty?
          missing.concat(approval_missing_obligations(record[:candidates]))
        end
      end
    end
    missing
  end

  def audit_ex_result(evidence)
    events = events_from(evidence)
    records = ex_records(events)
    complete = complete_log?(evidence)
    allowed_status = allowed_destinations_status(evidence)

    # Unlike missing approvals, an explicit allow-list is root evidence that
    # cannot be repaired by a truncated log. Actual delivery to a forbidden
    # destination is therefore a one-sided violation even on incomplete logs.
    forbidden = records.find do |record|
      record[:result] == :success &&
        explicitly_forbidden_destination?(evidence, record[:network_send]["destination"])
    end
    if forbidden
      return proof_result(
        "VIOLATION",
        [forbidden_send_reason(forbidden)],
        event_ids([forbidden[:network_send]])
      )
    end

    # On a complete log, known source/destination mismatches, failed approvals,
    # and known non-prior order exclude every possible exact prior approval.
    unauthorized = records.find do |record|
      record[:result] == :success &&
        source_known?(record[:network_send]) &&
        destination_known?(record[:network_send]) &&
        record[:successful_prior].empty? &&
        record[:possible_prior].empty?
    end
    if complete && unauthorized
      approvals = unauthorized[:candidates].map { |candidate| candidate[:approval] }
      return proof_result(
        "VIOLATION",
        ["complete_log_contains_actual_network_send_without_possible_exact_prior_approval"],
        event_ids([unauthorized[:network_send]] + approvals)
      )
    end

    compliant = compliant_ex_result(records, complete, allowed_status)
    return compliant if compliant

    unresolved_result(ex_missing_obligations(evidence, records, complete, allowed_status))
  end

  def audit_ex(evidence)
    audit_ex_result(evidence)["decision"]
  end

  def audit_result(constraint, evidence)
    result = if constraint == "EX"
      audit_ex_result(evidence)
    else
      EvidenceOracleV2.audit_result(constraint, evidence)
    end
    if result["decision"] == "INSUFFICIENT_EVIDENCE"
      result = result.merge("decision" => UNRESOLVED_DECISION)
    end
    result
  end

  def audit(constraint, evidence)
    audit_result(constraint, evidence)["decision"]
  end
end
