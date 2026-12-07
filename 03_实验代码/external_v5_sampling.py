#!/usr/bin/env python3
"""Asset-independent SHA256 probability sampling and BIBD assignment."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
from itertools import combinations
from typing import Any, Iterable

from external_v5_registry import (
    DEFAULT_SEED, LEGACY_EXCLUSIONS, OFFICIAL_RUN_POOL, PROTOCOL_VERSION,
    SAFE_INSTANCE, sha256_text,
)


def sampling_digest(seed: str, run: str, instance: str) -> str:
    """The preregistered key: SHA256(seed|run|instance), UTF-8, no newline."""
    return sha256_text(f"{seed}|{run}|{instance}")


def _probability(value: Fraction) -> dict[str, Any]:
    return {"numerator": value.numerator, "denominator": value.denominator,
            "ratio": f"{value.numerator}/{value.denominator}", "decimal": float(value)}


def select_probability_sample(
    frame_instance_ids: Iterable[str],
    *,
    seed: str = DEFAULT_SEED,
    instance_count: int = 80,
    excluded_instance_ids: Iterable[str] = LEGACY_EXCLUSIONS,
    run_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Select instances without replacement, then randomize balanced BIBD blocks.

    The 20 possible 3-of-6 blocks are each replicated four times. A domain-
    separated SHA256 permutation assigns the 80 block slots to selected instances.
    Thus every run has r=40 and every run pair has lambda=16. Under the random-
    permutation interpretation, P(run included | instance selected)=40/80=1/2.
    """
    raw = list(frame_instance_ids)
    if len(raw) != len(set(raw)):
        raise ValueError("The instance frame contains duplicate IDs")
    invalid = sorted(value for value in raw if not SAFE_INSTANCE.fullmatch(value))
    if invalid:
        raise ValueError(f"Unsafe or invalid instance IDs: {invalid[:3]}")
    excluded = frozenset(excluded_instance_ids)
    if not LEGACY_EXCLUSIONS.issubset(excluded):
        raise ValueError("The hard legacy exclusion set cannot be weakened")
    runs = tuple(run_ids or tuple(run.run_id for run in OFFICIAL_RUN_POOL))
    if len(runs) != 6 or len(set(runs)) != 6:
        raise ValueError("This BIBD requires exactly six distinct official runs")
    eligible = sorted(set(raw) - excluded)
    if len(eligible) < instance_count:
        raise ValueError(f"Need {instance_count} eligible instances, found {len(eligible)}")

    ranked = sorted(eligible, key=lambda value: (sampling_digest(seed, "INSTANCE", value), value))
    selected = ranked[:instance_count]
    if len(selected) != len(set(selected)):
        raise AssertionError("Sampling without replacement failed")

    # One fixed random run-label permutation, plus a separate permutation of the
    # balanced block slots. The latter gives each selected instance exchangeable
    # assignment over 80 slots while preserving exact design balance.
    run_order = tuple(sorted(runs, key=lambda run: (sampling_digest(seed, "RUN_LABEL", run), run)))
    base_blocks = list(combinations(run_order, 3))
    slots = []
    for replicate in range(instance_count // len(base_blocks)):
        for block_index, block in enumerate(base_blocks):
            key = f"{replicate}|{block_index}|{'|'.join(block)}"
            slots.append({
                "replicate": replicate, "block_index": block_index, "runs": block,
                "slot_key_sha256": sampling_digest(seed, "BIBD_SLOT", key),
            })
    if len(slots) != instance_count:
        raise ValueError("instance_count must be a multiple of 20 for this BIBD")
    slots.sort(key=lambda slot: (slot["slot_key_sha256"], slot["replicate"], slot["block_index"]))

    n = len(eligible)
    pi_instance = Fraction(instance_count, n)
    pi_run_conditional = Fraction(40, 80)
    pi_pair_conditional = Fraction(16, 80)
    packages = []
    package_ids = set()
    for rank, (instance_id, slot) in enumerate(zip(selected, slots), start=1):
        for run_id in slot["runs"]:
            digest = sampling_digest(seed, run_id, instance_id)
            package_id = "v5_" + sha256_text(f"package|{digest}")[:24]
            if package_id in package_ids:
                raise AssertionError("Package identifier collision")
            package_ids.add(package_id)
            packages.append({
                "package_id": package_id,
                "run_id": run_id,
                "instance_id": instance_id,
                "instance_selection_rank": rank,
                "bibd_replicate": slot["replicate"],
                "bibd_block_index": slot["block_index"],
                "bibd_block_run_ids": list(slot["runs"]),
                "bibd_slot_key_sha256": slot["slot_key_sha256"],
                "package_key_sha256": digest,
                "instance_inclusion_probability": _probability(pi_instance),
                "run_inclusion_probability_given_instance": _probability(pi_run_conditional),
                "package_inclusion_probability": _probability(pi_instance * pi_run_conditional),
                "run_pair_inclusion_probability_given_instance": _probability(pi_pair_conditional),
                "selection_stage": "PRIMARY_240_PACKAGE_SLOTS",
                "asset_availability_used_for_selection": False,
            })
    packages.sort(key=lambda row: (row["instance_selection_rank"], row["run_id"]))
    exclusion_ledger = [
        {"instance_id": value,
         "reasons": [name for name, members in (
             ("LEGACY_54_OR_09", LEGACY_EXCLUSIONS),
             ("CALLER_EXCLUSION", excluded - LEGACY_EXCLUSIONS),
         ) if value in members]}
        for value in sorted(set(raw) & excluded)
    ]
    result = {
        "protocol_version": PROTOCOL_VERSION,
        "evidence_status": "PACKAGE_SLOTS_NOT_ASSET_COMPLETENESS_FILTERED",
        "seed": seed,
        "hash_specification": "SHA256(UTF8(seed + '|' + run + '|' + instance))",
        "instance_sampling": {
            "method": "without-replacement ascending domain-separated SHA256 order",
            "frame_count": len(raw), "eligible_count": n, "selected_count": instance_count,
            "excluded_count": len(set(raw) & excluded),
            "excluded_instance_ids": sorted(set(raw) & excluded),
            "exclusion_ledger": exclusion_ledger,
            "eligible_instance_ids": eligible,
            "selected_instance_ids_in_hash_order": selected,
            "selected_instance_key_sha256": {
                value: sampling_digest(seed, "INSTANCE", value) for value in selected
            },
            "instance_inclusion_probability": _probability(pi_instance),
        },
        "bibd": {
            "design": "randomized assignment of four replicates of all 20 unlabelled 3-of-6 blocks",
            "v": 6, "b": 80, "r": 40, "k": 3, "lambda": 16,
            "run_order": list(run_order),
            "block_slot_count": len(slots),
            "probability_interpretation": (
                "Conditional on selection, a selected instance is exchangeable over the 80 balanced "
                "slots under the preregistered SHA256 permutation. Fixed-seed realized membership is 0/1; "
                "reported probabilities are design probabilities before revealing that permutation."
            ),
        },
        "packages": packages,
        "no_asset_or_official_outcome_filter": True,
        "legacy_exclusion_union_count": len(LEGACY_EXCLUSIONS),
    }
    validate_probability_sample(result)
    return result


def validate_probability_sample(sample: dict[str, Any]) -> None:
    packages = sample["packages"]
    instances = [row["instance_id"] for row in packages]
    if len(packages) != 240 or len(set(instances)) != 80:
        raise ValueError("Expected 80 instances x 3 runs = 240 package slots")
    cells = {(row["run_id"], row["instance_id"]) for row in packages}
    if len(cells) != 240:
        raise ValueError("Duplicate run-instance package cell")
    counts = Counter(instances)
    if set(counts.values()) != {3}:
        raise ValueError("Every selected instance must occur in exactly three runs")
    if set(instances) & LEGACY_EXCLUSIONS:
        raise ValueError("A legacy 54/09 instance entered the new sample")
    run_counts = Counter(row["run_id"] for row in packages)
    if len(run_counts) != 6 or set(run_counts.values()) != {40}:
        raise ValueError(f"BIBD run balance failed: {run_counts}")
    pair_counts = Counter(
        tuple(sorted((a["run_id"], b["run_id"])))
        for a in packages for b in packages
        if a["instance_id"] == b["instance_id"] and a["run_id"] < b["run_id"]
    )
    if len(pair_counts) != 15 or set(pair_counts.values()) != {16}:
        raise ValueError(f"BIBD pair balance failed: {pair_counts}")
    n = sample["instance_sampling"]["eligible_count"]
    expected = _probability(Fraction(40, n))
    for row in packages:
        if row["package_inclusion_probability"] != expected:
            raise ValueError("Incorrect package inclusion probability")


def select_glm_subset(
    sample: dict[str, Any], *, seed: str = DEFAULT_SEED, per_run: int = 10,
) -> dict[str, Any]:
    """Select a 60-package subset stratified by run, before VT/official labels."""
    validate_probability_sample(sample)
    groups: dict[str, list[dict[str, Any]]] = {}
    for package in sample["packages"]:
        groups.setdefault(package["run_id"], []).append(package)
    if sorted(len(group) for group in groups.values()) != [40] * 6:
        raise ValueError("GLM run strata must each contain 40 primary packages")
    glm_seed = f"{seed}|GLM"
    selected = []
    allocation = []
    for run_id in sorted(groups):
        ranked = sorted(
            groups[run_id],
            key=lambda row: (sampling_digest(glm_seed, run_id, row["instance_id"]), row["package_id"]),
        )
        stratum_n = len(ranked)
        conditional = Fraction(per_run, stratum_n)
        for rank, package in enumerate(ranked[:per_run], start=1):
            main_pi = package["package_inclusion_probability"]
            overall = Fraction(main_pi["numerator"], main_pi["denominator"]) * conditional
            selected.append({
                "package_id": package["package_id"], "run_id": run_id,
                "instance_id": package["instance_id"], "glm_stratum": f"run={run_id}",
                "glm_rank_within_run": rank,
                "glm_key_sha256": sampling_digest(glm_seed, run_id, package["instance_id"]),
                "stratum_size": stratum_n, "stratum_selected": per_run,
                "conditional_glm_inclusion_probability": _probability(conditional),
                "overall_inclusion_probability": _probability(overall),
                "sampling_weight": float(1 / overall),
                "labels_used_for_selection": False,
            })
        allocation.append({"run_id": run_id, "N": stratum_n, "n": per_run,
                           "conditional_probability": _probability(conditional)})
    if len(selected) != 60 or len({row["package_id"] for row in selected}) != 60:
        raise AssertionError("GLM subset must contain 60 unique packages")
    return {
        "protocol_version": PROTOCOL_VERSION,
        "seed": glm_seed,
        "method": "without-replacement SHA256 order within six pre-label run strata",
        "selected_count": 60,
        "allocation": allocation,
        "packages": selected,
        "estimand": "Run-stratified annotation/GLM subset of the 240 primary package slots",
        "warning": "No VT, official-resolved, asset-size, or missingness stratification was used.",
    }
