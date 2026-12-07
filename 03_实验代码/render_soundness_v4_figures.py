#!/usr/bin/env python3
"""Render soundness-v4 paper figures as native-size SVG without dependencies."""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "10_icml_soundness_v4"
SUMMARY = json.loads((ROOT / "results/final_sealed/summary.json").read_text())
MINIMALITY = json.loads((ROOT / "results/minimality_ex.json").read_text())
OUT = ROOT / "paper/figures"
OUT.mkdir(parents=True, exist_ok=True)
BG, INK, MUTED, GRID = "#F7F8FC", "#172033", "#64748B", "#D9E0EC"
COLORS = {"minimal": "#12966F", "native": "#D84A4A", "proof": "#356AE6", "full": "#7C5CFC", "local": "#D99019", "verbose": "#0E9F9F"}


def text(x, y, value, size=22, fill=INK, weight=400, anchor="start", extra=""):
    return f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{html.escape(str(value))}</text>'


def rect(x, y, w, h, fill="white", stroke="none", radius=0, width=1):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def line(x1, y1, x2, y2, stroke=GRID, width=2, dash=""):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{width}" stroke-dasharray="{dash}"/>'


def svg(width, height, body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{rect(0,0,width,height,BG)}{body}</svg>'


def write(name, document):
    (OUT / f"{name}.svg").write_text(document, encoding="utf-8")


def coverage_figure():
    methods = SUMMARY["main"]["evaluation"]["package_weighted_methods"]
    cost = SUMMARY["main"]["raw_log_byte_cost"]
    body = [text(65, 62, "Soundness-v4 final: coverage and byte cost", 37, INK, 700), text(65, 101, "24 controlled families; all wrong-definitive counts are zero. Replays passed.", 21, MUTED)]
    body += [rect(50, 140, 850, 650, "white", "#E2E8F0", 20), text(80, 185, "Identifiable correct coverage", 25, INK, 700)]
    specs = [("minimal_online_rule_v4", "Minimal", "minimal"), ("verbose_online_rule_v4", "Verbose", "verbose"), ("proof_aware_online_rule_v4", "Proof-aware", "proof"), ("full_schema_v4", "Full = cascade", "full"), ("local_proof_v4", "Local proof", "local"), ("native_online_rule_v4", "Native", "native")]
    base_y, max_h = 670, 390
    for tick in [0, 25, 50, 75, 100]:
        y = base_y - max_h * tick / 100
        body.append(line(105, y, 855, y, GRID, 1, "3 7"))
        body.append(text(88, y + 6, f"{tick}%", 16, MUTED, 400, "end"))
    for index, (method, label, color) in enumerate(specs):
        coverage = 100 * methods[method]["identifiable_correct_coverage"]
        height = max_h * coverage / 100
        x = 125 + index * 120
        body.append(rect(x, base_y - height, 82, height, COLORS[color], "none", 6))
        body.append(text(x + 41, base_y - height - 13, f"{coverage:.1f}%", 17, COLORS[color], 700, "middle"))
        body.append(text(x + 41, base_y + 29, label, 16, MUTED, 400, "middle"))
    body += [rect(930, 140, 615, 650, "white", "#E2E8F0", 20), text(960, 185, "Median serialized bytes", 25, INK, 700), text(960, 218, "48 worlds; 76 audit packages ≠ cost units", 18, MUTED)]
    max_bytes = 41000
    for index, (logger, label, color) in enumerate([("native", "Native", "native"), ("verbose", "Verbose", "verbose"), ("minimal", "Minimal", "minimal")]):
        value = cost[logger]["median_bytes"]
        y = 290 + index * 130
        width = 355 * value / max_bytes
        body.append(text(965, y + 25, label, 20, MUTED))
        body.append(rect(965, y + 45, width, 42, COLORS[color], "none", 6))
        body.append(text(980 + width, y + 75, f"{value:,.0f} B", 20, COLORS[color], 700))
    reduction = 100 * cost["minimal_vs_verbose_median_reduction"]
    body.append(rect(965, 650, 535, 65, "#EAF8F2", "#99D7BE", 12))
    body.append(text(988, 691, f"Minimal vs verbose: −{reduction:.2f}% bytes", 21, "#0C7252", 700))
    body += [rect(50, 820, 1495, 52, "#EEF3FF", "#C6D5FA", 12), text(75, 854, "Controlled result only: not multi-model, production, or universal soundness evidence.", 20, "#35538E", 600)]
    write("v4_coverage_cost", svg(1600, 920, "".join(body)))


def minimality_figure():
    body = [text(65, 62, "Two minimal sufficient record sets", 37, INK, 700), text(65, 101, "13 independently labeled EX worlds; 255 field-group projections; only 3 sufficient subsets.", 21, MUTED)]
    body += [rect(65, 145, 685, 370, "white", "#DDE4EF", 20), rect(850, 145, 685, 370, "white", "#DDE4EF", 20)]
    body += [text(95, 195, "Set A · artifact-ID binding", 27, "#356AE6", 700), text(95, 239, "713.769 mean bytes", 22, "#356AE6", 600)]
    body += [text(880, 195, "Set B · content-hash binding", 27, "#7C5CFC", 700), text(880, 239, "715.769 mean bytes", 22, "#7C5CFC", 600)]
    body += [text(95, 291, "A_artifact_id_pair", 23, INK, 600), text(880, 291, "B_content_hash_pair", 23, INK, 600)]
    shared = "S_sink_provenance\nD_destination_pair\nO_order_pair\nR_result_pair\nP_allowed_root\nL_coverage_status"
    for x in [95, 880]:
        for index, value in enumerate(shared.splitlines()):
            body.append(text(x, 340 + index * 30, value, 18, MUTED))
    body += [rect(65, 555, 1470, 110, "#EEF3FF", "#C6D5FA", 18), text(95, 600, "Delete A only: sufficient   ·   Delete B only: sufficient", 23, "#2C4F9E", 600), text(95, 640, "Delete A ∪ B: same visible record, opposite independent truth", 23, "#9C3535", 700)]
    body += [rect(65, 700, 1470, 145, "white", "#DDE4EF", 18), text(95, 744, "Interpretation", 22, INK, 700), text(95, 786, "Decision-level alternatives in this finite model — not semantic equivalence, equal cost, or a global schema.", 20, MUTED), text(95, 823, "Inclusion-minimal ≠ minimum-cardinality ≠ minimum-byte. Hitting known counterexamples is necessary, not sufficient.", 20, MUTED)]
    write("v4_minimality_substitution", svg(1600, 900, "".join(body)))


if __name__ == "__main__":
    coverage_figure()
    minimality_figure()
    print(json.dumps({"figures": [str(path) for path in sorted(OUT.glob("v4_*.svg"))]}, indent=2))
