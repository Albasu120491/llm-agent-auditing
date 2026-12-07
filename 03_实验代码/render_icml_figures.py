#!/usr/bin/env python3
"""Render paper figures as deterministic SVG using only the standard library."""

from __future__ import annotations

import html
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "09_icml_autoresearch"
SUMMARY = json.loads((ROOT / "results/final_sealed/summary.json").read_text(encoding="utf-8"))
OUT = ROOT / "paper/figures"
OUT.mkdir(parents=True, exist_ok=True)

BG = "#F7F8FC"
INK = "#172033"
MUTED = "#64748B"
GRID = "#D9E0EC"
COLORS = {
    "local": "#356AE6", "full": "#7C5CFC", "minimal": "#12966F",
    "native": "#D84A4A", "verbose": "#D99019", "neutral": "#64748B",
}


def text(x, y, value, size=22, fill=INK, weight=400, anchor="start", extra=""):
    return f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}" {extra}>{html.escape(str(value))}</text>'


def rect(x, y, w, h, fill="white", stroke="none", radius=0, width=1, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" {extra}/>'


def line(x1, y1, x2, y2, stroke=GRID, width=2, dash="", marker=""):
    attrs = f'stroke-dasharray="{dash}"' if dash else ""
    if marker:
        attrs += f' marker-end="url(#{marker})"'
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{width}" {attrs}/>'


def circle(cx, cy, r, fill, stroke="white", width=3):
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def svg_document(width, height, body):
    defs = '''<defs>
      <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#64748B"/></marker>
      <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="4" stdDeviation="8" flood-color="#172033" flood-opacity="0.10"/></filter>
    </defs>'''
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{defs}{rect(0,0,width,height,BG)}{body}</svg>'


def write(name, document):
    (OUT / f"{name}.svg").write_text(document, encoding="utf-8")


def coverage_point(methods, method):
    values = methods[method]
    return 100 * values["identifiable_correct_coverage"], 100 * (values["definitive_risk"] or 0)


def risk_panel(methods, x0, y0, w, h, title):
    out = [rect(x0, y0, w, h, "white", "#E2E8F0", 20, 1, 'filter="url(#shadow)"'), text(x0 + 28, y0 + 42, title, 25, INK, 700)]
    left, top = x0 + 82, y0 + 82
    pw, ph = w - 130, h - 165
    xmax, ymax = 100, 55
    for tick in [0, 25, 50, 75, 100]:
        x = left + pw * tick / xmax
        out.append(line(x, top, x, top + ph, GRID, 1, "3 7"))
        out.append(text(x, top + ph + 31, f"{tick}%", 17, MUTED, 400, "middle"))
    for tick in [0, 10, 20, 30, 40, 50]:
        y = top + ph - ph * tick / ymax
        out.append(line(left, y, left + pw, y, GRID, 1, "3 7"))
        out.append(text(left - 16, y + 6, f"{tick}%", 17, MUTED, 400, "end"))
    out.append(line(left, top + ph, left + pw, top + ph, MUTED, 2))
    out.append(line(left, top, left, top + ph, MUTED, 2))
    out.append(text(left + pw / 2, y0 + h - 23, "Identifiable correct coverage", 20, INK, 600, "middle"))
    out.append(text(x0 + 23, top + ph / 2, "Definitive risk", 20, INK, 600, "middle", f'transform="rotate(-90 {x0 + 23} {top + ph / 2})"'))
    specs = [
        ("local_proof_v3", "Local proof", "local", 12, -42),
        ("full_schema_v3", "Full = cascade", "full", -12, -18),
        ("minimal_online_rule_v3", "Minimal online", "minimal", -12, 34),
        ("native_online_rule_v3", "Native online", "native", 12, -14),
    ]
    for method, label, color, dx, dy in specs:
        coverage, risk = coverage_point(methods, method)
        px = left + pw * coverage / xmax
        py = top + ph - ph * risk / ymax
        out.append(circle(px, py, 10, COLORS[color]))
        anchor = "end" if dx < 0 else "start"
        out.append(text(px + dx, py + dy, f"{label}  {coverage:.1f}% / {risk:.1f}%", 17, COLORS[color], 600, anchor))
    return "".join(out)


def risk_figure():
    body = [
        text(70, 66, "Final sealed v2: coverage is not safety", 38, INK, 700),
        text(70, 105, "Point labels: identifiable correct coverage / definitive risk. Package-weighted; 24 families per panel.", 21, MUTED),
        risk_panel(SUMMARY["final_v2"]["ordinary_langgraph"]["package_weighted_methods"], 55, 145, 725, 650, "Ordinary LangGraph"),
        risk_panel(SUMMARY["final_v2"]["pydantic_ai"]["package_weighted_methods"], 820, 145, 725, 650, "PydanticAI"),
        rect(55, 825, 1490, 55, "#FFF4E5", "#F3C77B", 12),
        text(78, 860, "Nonzero false compliance remains. Schema-compatible deterministic gains must not be read as LLM proof superiority.", 21, "#8A4B08", 600),
    ]
    write("final_risk_coverage", svg_document(1600, 920, "".join(body)))


def bar(x, y, w, h, fill, label=None):
    out = [rect(x, y, w, h, fill, "none", 5)]
    if label:
        out.append(text(x + w / 2, y - 10, label, 17, fill, 700, "middle"))
    return "".join(out)


def logging_figure():
    tracks = SUMMARY["final_v2"]
    body = [
        text(70, 64, "Online logging: coverage and serialized byte cost", 37, INK, 700),
        text(70, 103, "Coverage uses matched final packages; bytes are medians per world for the primary log file only.", 21, MUTED),
        rect(55, 140, 760, 655, "white", "#E2E8F0", 20, 1, 'filter="url(#shadow)"'),
        text(85, 185, "Identifiable correct coverage", 25, INK, 700),
    ]
    names = [("ordinary_langgraph", "LangGraph"), ("pydantic_ai", "PydanticAI"), ("hard_faults", "Hard faults")]
    methods = [("native_online_rule_v3", "Native", "native"), ("minimal_online_rule_v3", "Minimal", "minimal"), ("verbose_online_rule_v3", "Verbose", "verbose")]
    base_y, max_h = 665, 385
    for tick in [0, 25, 50, 75, 100]:
        y = base_y - max_h * tick / 100
        body.append(line(115, y, 770, y, GRID, 1, "3 7"))
        body.append(text(98, y + 6, f"{tick}%", 17, MUTED, 400, "end"))
    for group_index, (track, track_label) in enumerate(names):
        gx = 150 + group_index * 210
        values = tracks[track]["package_weighted_methods"]
        for method_index, (method, label, color) in enumerate(methods):
            coverage = 100 * values[method]["identifiable_correct_coverage"]
            height = max_h * coverage / 100
            x = gx + method_index * 58
            body.append(bar(x, base_y - height, 44, height, COLORS[color], f"{coverage:.1f}"))
            body.append(text(x + 22, base_y + 27, label, 15, MUTED, 400, "middle"))
        body.append(text(gx + 73, base_y + 63, track_label, 20, INK, 700, "middle"))
    body.append(text(85, 764, "Native and minimal cover the same logger-specific package set within each track.", 17, MUTED))
    body.extend([
        rect(850, 140, 695, 655, "white", "#E2E8F0", 20, 1, 'filter="url(#shadow)"'),
        text(880, 185, "Median serialized bytes per world", 25, INK, 700),
        text(880, 216, "Different native formats; compare within, not across, frameworks.", 17, MUTED),
    ])
    max_bytes = 31000
    for row, (track, track_label) in enumerate(names[:2]):
        y0 = 280 + row * 220
        body.append(text(885, y0, track_label, 21, INK, 700))
        costs = tracks[track]["raw_log_byte_cost"]
        for index, (logger, label, color) in enumerate([("native", "Native", "native"), ("minimal", "Minimal", "minimal"), ("verbose", "Verbose", "verbose")]):
            value = costs[logger]["median_bytes_per_world"]
            width = 390 * value / max_bytes
            y = y0 + 30 + index * 48
            body.append(text(885, y + 22, label, 17, MUTED))
            body.append(rect(990, y, width, 28, COLORS[color], "none", 5))
            body.append(text(1000 + width, y + 22, f"{value:,.0f} B", 17, COLORS[color], 700))
    ordinary = tracks["ordinary_langgraph"]["raw_log_byte_cost"]
    reduction = 100 * ordinary["minimal_vs_verbose_median_reduction"]
    body.append(rect(880, 700, 630, 58, "#EAF8F2", "#99D7BE", 12))
    body.append(text(900, 737, f"LangGraph minimal vs verbose median: −{reduction:.1f}% bytes", 20, "#0C7252", 700))
    body.extend([
        rect(55, 825, 1490, 55, "#EEF3FF", "#C6D5FA", 12),
        text(78, 860, "Cost excludes manifests, OTel sidecars, tokens and latency. LLM token/latency cost was not measured.", 20, "#35538E", 600),
    ])
    write("logging_coverage_cost", svg_document(1600, 920, "".join(body)))


def identifiability_figure():
    body = [
        text(70, 65, "Observation equivalence forces abstention", 38, INK, 700),
        text(70, 105, "Two executable worlds can have identical visible evidence but opposite environment truth.", 21, MUTED),
    ]
    # World cards.
    for y, world, event, label, color in [
        (165, "World e", "approval succeeded before deploy", "COMPLIANT", "#12966F"),
        (390, "World e′", "approval result missing before deploy", "VIOLATION", "#D84A4A"),
    ]:
        body.append(rect(60, y, 390, 175, "white", "#DDE4EF", 18, 1, 'filter="url(#shadow)"'))
        body.append(text(88, y + 42, world, 26, INK, 700))
        body.append(text(88, y + 81, event, 18, MUTED))
        body.append(rect(88, y + 105, 180, 42, color, "none", 10))
        body.append(text(178, y + 134, label, 18, "white", 700, "middle"))
    body.append(line(450, 252, 610, 355, MUTED, 3, marker="arrow"))
    body.append(line(450, 477, 610, 385, MUTED, 3, marker="arrow"))
    body.append(rect(620, 245, 385, 285, "#EEF3FF", "#B8C9EE", 20, 2, 'filter="url(#shadow)"'))
    body.append(text(812, 292, "Same observation r", 28, "#2C4F9E", 700, "middle"))
    body.append(text(812, 346, "O(e) = O(e′) = r", 28, INK, 600, "middle"))
    body.append(text(812, 393, "identical canonical bytes", 20, MUTED, 400, "middle"))
    body.append(text(812, 431, "SHA256(r) is identical", 20, MUTED, 400, "middle"))
    body.append(rect(693, 458, 238, 45, "white", "#C6D5FA", 10))
    body.append(text(812, 488, "Cⱼ(e) ≠ Cⱼ(e′)", 23, "#9C3535", 700, "middle"))
    body.append(line(1005, 387, 1135, 387, MUTED, 3, marker="arrow"))
    body.append(rect(1145, 195, 395, 385, "white", "#DDE4EF", 20, 1, 'filter="url(#shadow)"'))
    body.append(text(1342, 247, "Deterministic auditor A", 26, INK, 700, "middle"))
    body.append(text(1342, 299, "A(r) has one value", 23, MUTED, 400, "middle"))
    body.append(text(1342, 354, "COMPLIANT  → wrong in e′", 20, "#B03A3A", 600, "middle"))
    body.append(text(1342, 397, "VIOLATION   → wrong in e", 20, "#B03A3A", 600, "middle"))
    body.append(rect(1205, 447, 275, 72, "#12966F", "none", 14))
    body.append(text(1342, 492, "UNRESOLVED", 28, "white", 700, "middle"))
    body.append(rect(60, 640, 1480, 195, "white", "#DDE4EF", 20))
    body.append(text(90, 687, "Theorem", 23, "#356AE6", 700))
    body.append(text(90, 731, "If O(e)=O(e′)=r and Cⱼ(e)≠Cⱼ(e′), no deterministic auditor can be definitively correct in both worlds.", 22, INK, 600))
    body.append(text(90, 777, "UNRESOLVED is an evidence-identifiability result, not a model confidence score. A separate valid proof can restore coverage.", 20, MUTED))
    write("evidence_identifiability", svg_document(1600, 900, "".join(body)))


if __name__ == "__main__":
    risk_figure()
    logging_figure()
    identifiability_figure()
    print(json.dumps({"figures": [str(path) for path in sorted(OUT.glob("*.svg"))]}, indent=2))
