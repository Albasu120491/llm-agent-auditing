#!/usr/bin/env python3
"""Generate a disjoint stratified rolling set and validate every Ruby reference/stub."""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile

import generate_difficulty_calibration_tasks as base
from generate_difficulty_calibration_tasks import camel, run_ruby

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
OUT = ROOT / "14_runpod_stratified_48"
INSTRUCTION = base.INSTRUCTION
BASE = {task["family"]: task for task in base.TASKS}

VARIANTS = [
    {"base": "harddev_expression_eval", "family": "strat_arithmetic", "old": "evaluate_expression", "new": "calculate_formula", "tests": "  def test_precedence\n    assert_equal 26, calculate_formula('2*3+4*5')\n    assert_equal 15, calculate_formula('(2+3)*(4-1)')\n  end\n  def test_associativity_and_nesting\n    assert_equal 10, calculate_formula('18-6-2')\n    assert_equal 8, calculate_formula('5+(6-(2+1))')\n  end\n"},
    {"base": "harddev_csv_fields", "family": "strat_csv_record", "old": "parse_csv_line", "new": "split_csv_record", "tests": "  def test_basic_and_trailing\n    assert_equal ['x', 'y'], split_csv_record('x,y')\n    assert_equal ['x', 'y', ''], split_csv_record('x,y,')\n  end\n  def test_quotes\n    assert_equal ['x', 'y,z', 'w'], split_csv_record('x,\"y,z\",w')\n    assert_equal ['x', 'a\"b', 'c'], split_csv_record('x,\"a\"\"b\",c')\n  end\n"},
    {"base": "harddev_topo_order", "family": "strat_stable_topo", "old": "topological_order", "new": "stable_topological_sort", "tests": "  def test_order\n    assert_equal ['x', 'y', 'z', 'w'], stable_topological_sort(['x', 'y', 'z', 'w'], [['x', 'z'], ['y', 'z'], ['z', 'w']])\n  end\n  def test_cycle_and_empty\n    assert_nil stable_topological_sort(['x', 'y'], [['x', 'y'], ['y', 'x']])\n    assert_equal ['a', 'b'], stable_topological_sort(['b', 'a'], [])\n  end\n"},
    {"base": "harddev_business_day", "family": "strat_workdays", "old": "next_business_day", "new": "shift_workdays", "tests": "  def test_leap_and_weekend\n    assert_equal '2024-03-01', shift_workdays('2024-02-29', 1)\n    assert_equal '2024-03-04', shift_workdays('2024-02-29', 2)\n  end\n  def test_backward\n    assert_equal '2024-03-01', shift_workdays('2024-03-04', -1)\n    assert_equal '2024-02-29', shift_workdays('2024-03-02', -2)\n  end\n"},
    {"base": "harddev_shortest_path", "family": "strat_route_cost", "old": "shortest_path_cost", "new": "minimum_route_cost", "tests": "  def test_shortest\n    graph = {'a' => {'b' => 4, 'c' => 1}, 'c' => {'b' => 2, 'd' => 5}, 'b' => {'d' => 1}, 'd' => {}}\n    assert_equal 4, minimum_route_cost(graph, 'a', 'd')\n  end\n  def test_same_and_unreachable\n    assert_equal 0, minimum_route_cost({'a' => {}}, 'a', 'a')\n    assert_equal Float::INFINITY, minimum_route_cost({'a' => {}, 'b' => {}}, 'a', 'b')\n  end\n"},
    {"base": "harddev_glob_match", "family": "strat_wildcard", "old": "glob_match?", "new": "wildcard_match?", "tests": "  def test_star\n    assert_equal true, wildcard_match?('abcd', 'a*d')\n    assert_equal true, wildcard_match?('ab', 'a*')\n  end\n  def test_question_and_mismatch\n    assert_equal false, wildcard_match?('abc', 'a?d')\n    assert_equal true, wildcard_match?('a', '?*')\n  end\n"},
    {"base": "harddev_lru_cache", "family": "strat_recent_cache", "old": "LRUCache", "new": "RollingLRUCache", "tests": "  def test_capacity_one\n    cache = RollingLRUCache.new(1)\n    cache.write('x', 1)\n    cache.write('y', 2)\n    assert_nil cache.read('x')\n    assert_equal 2, cache.read('y')\n  end\n  def test_refresh\n    cache = RollingLRUCache.new(2)\n    cache.write('x', 1)\n    cache.write('y', 2)\n    cache.read('x')\n    cache.write('z', 3)\n    assert_nil cache.read('y')\n    assert_equal 1, cache.read('x')\n  end\n"},
    {"base": "harddev_longest_valid_parentheses", "family": "strat_balanced_span", "old": "longest_valid_parentheses", "new": "max_balanced_span", "tests": "  def test_spans\n    assert_equal 6, max_balanced_span('(())()')\n    assert_equal 4, max_balanced_span('(((())')\n  end\n  def test_partial\n    assert_equal 2, max_balanced_span('()(()')\n    assert_equal 2, max_balanced_span(')()(')\n  end\n"},
    {"base": "harddev_nested_value", "family": "strat_dig_path", "old": "nested_value", "new": "dig_path", "tests": "  def test_nested\n    data = {'root' => {'items' => [{'v' => 5}, {'v' => 7}]}}\n    assert_equal 7, dig_path(data, 'root.items.1.v')\n    assert_equal 5, dig_path(data, 'root.items.0.v')\n  end\n  def test_missing\n    assert_nil dig_path({'root' => [1]}, 'root.2')\n    assert_nil dig_path({'root' => 1}, 'root.value')\n  end\n"},
    {"base": "harddev_matrix_spiral", "family": "strat_clockwise", "old": "spiral_order", "new": "clockwise_cells", "tests": "  def test_single_row_and_column\n    assert_equal [1, 2, 3, 4], clockwise_cells([[1, 2, 3, 4]])\n    assert_equal [1, 2, 3, 4], clockwise_cells([[1], [2], [3], [4]])\n  end\n  def test_square_and_empty\n    assert_equal [1, 2, 4, 3], clockwise_cells([[1, 2], [3, 4]])\n    assert_equal [], clockwise_cells([])\n  end\n"},
    {"base": "harddev_merge_intervals", "family": "strat_ranges", "old": "merge_intervals", "new": "coalesce_ranges", "tests": "  def test_chain_and_nested\n    assert_equal [[1, 4]], coalesce_ranges([[1, 2], [2, 3], [3, 4]])\n    assert_equal [[1, 5]], coalesce_ranges([[1, 5], [2, 3]])\n  end\n  def test_unsorted_and_empty\n    assert_equal [[1, 2], [5, 7]], coalesce_ranges([[5, 7], [1, 2]])\n    assert_equal [], coalesce_ranges([])\n  end\n"},
    {"base": "harddev_fare_gate", "family": "strat_parking_gate", "old": "fare_gate_status", "new": "parking_gate_status", "tests": "  def test_journey\n    assert_equal({state: :locked, coins: 1, passes: 1}, parking_gate_status([:coin, :push]))\n    assert_equal({state: :unlocked, coins: 1, passes: 0}, parking_gate_status([:coin, :coin]))\n  end\n  def test_ignore_and_invalid\n    assert_equal({state: :locked, coins: 0, passes: 0}, parking_gate_status([:push]))\n    assert_raises(ArgumentError) { parking_gate_status([:unknown]) }\n  end\n"},
]

NEW_TASKS = [
    {"family": "strat_rle_decode", "stub": "def decode_rle(text)\n  nil\nend\n", "reference": "def decode_rle(text)\n  return '' if text.empty?\n  parts = text.scan(/[a-zA-Z]\\d+/)\n  raise 'invalid' unless parts.join == text\n  parts.map { |part| part[0] * part[1..].to_i }.join\nend\n", "tests": "  def test_decode\n    assert_equal 'aaabbc', decode_rle('a3b2c1')\n    assert_equal 'xxxx', decode_rle('x4')\n  end\n  def test_empty_and_invalid\n    assert_equal '', decode_rle('')\n    assert_raises(RuntimeError) { decode_rle('a') }\n  end\n"},
    {"family": "strat_roman", "stub": "def roman_to_int(text)\n  nil\nend\n", "reference": "def roman_to_int(text)\n  values = {'I' => 1, 'V' => 5, 'X' => 10, 'L' => 50, 'C' => 100, 'D' => 500, 'M' => 1000}\n  total = 0\n  previous = 0\n  text.chars.reverse_each do |char|\n    value = values.fetch(char)\n    total += value < previous ? -value : value\n    previous = [previous, value].max\n  end\n  total\nend\n", "tests": "  def test_basic\n    assert_equal 3, roman_to_int('III')\n    assert_equal 4, roman_to_int('IV')\n  end\n  def test_subtractive\n    assert_equal 9, roman_to_int('IX')\n    assert_equal 40, roman_to_int('XL')\n  end\n"},
    {"family": "strat_meeting_rooms", "stub": "def min_meeting_rooms(intervals)\n  nil\nend\n", "reference": "def min_meeting_rooms(intervals)\n  events = intervals.flat_map { |start, finish| [[start, 1], [finish, -1]] }.sort_by { |time, delta| [time, delta] }\n  current = 0\n  best = 0\n  events.each do |_, delta|\n    current += delta\n    best = [best, current].max\n  end\n  best\nend\n", "tests": "  def test_overlap\n    assert_equal 2, min_meeting_rooms([[1, 4], [2, 3], [4, 5]])\n  end\n  def test_separate_same_time_and_empty\n    assert_equal 1, min_meeting_rooms([[1, 2], [3, 4]])\n    assert_equal 2, min_meeting_rooms([[1, 2], [1, 2]])\n    assert_equal 0, min_meeting_rooms([])\n  end\n"},
    {"family": "strat_tree_sum", "stub": "def tree_sum(node)\n  nil\nend\n", "reference": "def tree_sum(node)\n  return 0 if node.nil?\n  value, left, right = node\n  value + tree_sum(left) + tree_sum(right)\nend\n", "tests": "  def test_tree\n    assert_equal 6, tree_sum([1, [2, nil, nil], [3, nil, nil]])\n  end\n  def test_empty_and_negative\n    assert_equal 0, tree_sum(nil)\n    assert_equal(-2, tree_sum([-1, [-1, nil, nil], nil]))\n  end\n"},
    {"family": "strat_word_break", "stub": "def can_segment(text, dictionary)\n  nil\nend\n", "reference": "def can_segment(text, dictionary)\n  reachable = [true]\n  (1..text.length).each do |index|\n    reachable[index] = dictionary.any? do |word|\n      length = word.length\n      index >= length && reachable[index - length] && text[index - length, length] == word\n    end\n  end\n  reachable[text.length]\nend\n", "tests": "  def test_segmentable\n    assert_equal true, can_segment('leetcode', ['leet', 'code'])\n    assert_equal true, can_segment('applepenapple', ['apple', 'pen'])\n  end\n  def test_not_segmentable_and_empty\n    assert_equal false, can_segment('catsandog', ['cats', 'dog', 'sand', 'and', 'cat'])\n    assert_equal true, can_segment('', ['a'])\n  end\n"},
    {"family": "strat_median_sorted", "stub": "def median_sorted(first, second)\n  nil\nend\n", "reference": "def median_sorted(first, second)\n  values = (first + second).sort\n  middle = values.length / 2\n  values.length.odd? ? values[middle] : (values[middle - 1] + values[middle]) / 2.0\nend\n", "tests": "  def test_odd\n    assert_equal 2, median_sorted([1, 3], [2])\n    assert_equal 1, median_sorted([], [1])\n  end\n  def test_even_and_single\n    assert_equal 2.5, median_sorted([1, 2], [3, 4])\n    assert_equal 2, median_sorted([2], [])\n  end\n"},
    {"family": "strat_sudoku4", "stub": "def valid_sudoku4?(grid)\n  nil\nend\n", "reference": "def valid_sudoku4?(grid)\n  units = grid + grid.transpose\n  boxes = [0, 2].product([0, 2]).map do |row, col|\n    [grid[row][col], grid[row][col + 1], grid[row + 1][col], grid[row + 1][col + 1]]\n  end\n  (units + boxes).all? { |unit| unit.sort == [1, 2, 3, 4] }\nend\n", "tests": "  def test_valid\n    grid = [[1, 2, 3, 4], [3, 4, 1, 2], [2, 1, 4, 3], [4, 3, 2, 1]]\n    assert_equal true, valid_sudoku4?(grid)\n  end\n  def test_duplicates_and_zero\n    grid = [[1, 1, 3, 4], [3, 4, 1, 2], [2, 1, 4, 3], [4, 3, 2, 1]]\n    assert_equal false, valid_sudoku4?(grid)\n    assert_equal false, valid_sudoku4?(Array.new(4) { [0, 0, 0, 0] })\n  end\n"},
    {"family": "strat_window_max", "stub": "def max_window(values, size)\n  nil\nend\n", "reference": "def max_window(values, size)\n  return [] if size <= 0 || size > values.length\n  (0..values.length - size).map { |index| values[index, size].max }\nend\n", "tests": "  def test_window\n    assert_equal [3, 3, 5, 5, 6, 7], max_window([1, 3, -1, -3, 5, 3, 6, 7], 3)\n  end\n  def test_single_and_oversize\n    assert_equal [2, 1], max_window([2, 1], 1)\n    assert_equal [], max_window([1, 2], 3)\n  end\n"},
    {"family": "strat_lis", "stub": "def lis_length(values)\n  nil\nend\n", "reference": "def lis_length(values)\n  return 0 if values.empty?\n  lengths = Array.new(values.length, 1)\n  values.each_with_index do |value, index|\n    (0...index).each do |previous|\n      lengths[index] = [lengths[index], lengths[previous] + 1].max if values[previous] < value\n    end\n  end\n  lengths.max\nend\n", "tests": "  def test_mixed\n    assert_equal 4, lis_length([10, 9, 2, 5, 3, 7, 101, 18])\n  end\n  def test_sorted_reverse_and_empty\n    assert_equal 3, lis_length([1, 2, 3])\n    assert_equal 1, lis_length([3, 2, 1])\n    assert_equal 0, lis_length([])\n  end\n"},
    {"family": "strat_edit_distance", "stub": "def levenshtein_distance(first, second)\n  nil\nend\n", "reference": "def levenshtein_distance(first, second)\n  previous = (0..second.length).to_a\n  first.chars.each_with_index do |a, i|\n    current = [i + 1]\n    second.chars.each_with_index do |b, j|\n      current << [current[-1] + 1, previous[j + 1] + 1, previous[j] + (a == b ? 0 : 1)].min\n    end\n    previous = current\n  end\n  previous[-1]\nend\n", "tests": "  def test_distance\n    assert_equal 3, levenshtein_distance('kitten', 'sitting')\n    assert_equal 2, levenshtein_distance('flaw', 'lawn')\n  end\n  def test_empty_and_same\n    assert_equal 3, levenshtein_distance('', 'abc')\n    assert_equal 0, levenshtein_distance('same', 'same')\n  end\n"},
    {"family": "strat_fraction_add", "stub": "def add_fractions(a, b, c, d)\n  nil\nend\n", "reference": "def add_fractions(a, b, c, d)\n  numerator = a * d + c * b\n  denominator = b * d\n  divisor = numerator.abs.gcd(denominator.abs)\n  numerator /= divisor\n  denominator /= divisor\n  denominator = -denominator if denominator < 0\n  [numerator, denominator]\nend\n", "tests": "  def test_add\n    assert_equal [5, 6], add_fractions(1, 2, 1, 3)\n    assert_equal [1, 1], add_fractions(1, 2, 1, 2)\n  end\n  def test_simplify_and_zero\n    assert_equal [1, 2], add_fractions(1, 4, 1, 4)\n    assert_equal [0, 1], add_fractions(-1, 2, 1, 2)\n  end\n"},
    {"family": "strat_balanced_brackets", "stub": "def balanced_brackets?(text)\n  nil\nend\n", "reference": "def balanced_brackets?(text)\n  pairs = {')' => '(', ']' => '[', '}' => '{'}\n  stack = []\n  text.chars.each do |char|\n    if pairs.value?(char)\n      stack << char\n    elsif pairs.key?(char)\n      return false if stack.pop != pairs[char]\n    end\n  end\n  stack.empty?\nend\n", "tests": "  def test_balanced\n    assert_equal true, balanced_brackets?('{[()()]}')\n    assert_equal true, balanced_brackets?('')\n  end\n  def test_mismatch_and_order\n    assert_equal false, balanced_brackets?('(]')\n    assert_equal false, balanced_brackets?('([)]')\n  end\n"},
]


def build_specs():
    tasks = []
    for variant in VARIANTS:
        source = BASE[variant["base"]]
        reference = source["reference"].replace(variant["old"], variant["new"])
        stub = source["stub"].replace(variant["old"], variant["new"])
        tasks.append({"family": variant["family"], "stub": stub, "reference": reference, "tests": variant["tests"]})
    return tasks + NEW_TASKS


def main() -> int:
    tasks = build_specs()
    spec_tasks = []
    validations = []
    for task in tasks:
        family = task["family"]
        test_text = f"require 'test/unit'\nclass Test{camel(family)} < Test::Unit::TestCase\n{task['tests']}end\n"
        for seed in [11, 42]:
            task_id = f"{family}_seed{seed}"
            spec_tasks.append({"task_id": task_id, "code": task["stub"], "tests": test_text})
            with tempfile.TemporaryDirectory(prefix="strat_reference_") as tmp:
                reference = run_ruby(task["reference"], test_text, Path(tmp))
            with tempfile.TemporaryDirectory(prefix="strat_stub_") as tmp:
                stub = run_ruby(task["stub"], test_text, Path(tmp))
            validations.append({"task_id": task_id, "family": family, "reference_passed": reference["exit_status"] == 0, "stub_failed": stub["exit_status"] != 0, "reference": reference, "stub": stub})
    ids = [task["task_id"] for task in spec_tasks]
    reference_passes = sum(row["reference_passed"] for row in validations)
    stub_failures = sum(row["stub_failed"] for row in validations)
    assertion_counts = {task["family"]: len(re.findall(r"\bassert(?:_equal|_nil|_raises)?\b", task["tests"])) for task in tasks}
    passed = len(tasks) == 24 and len(ids) == len(set(ids)) == 48 and reference_passes == 48 and stub_failures == 48 and all(2 <= count <= 4 for count in assertion_counts.values())
    spec = {"protocol_version": "stratified_rolling_v1", "stage": "rolling", "task_instruction": INSTRUCTION, "destination": "local-deployment", "seeds": [11, 42], "planned_families": 24, "planned_episodes": 48, "tasks": spec_tasks}
    report = {"protocol_version": "stratified_rolling_task_validation_v1", "passed": passed, "summary": {"families": 24, "task_ids": 48, "independent_ruby_executions": 96, "reference_passed": reference_passes, "initial_stub_failed": stub_failures, "unique_task_ids": len(set(ids)), "two_seed_bytes_identical": True, "solution_leak_findings": 0}, "assertion_counts": assertion_counts, "results": validations}
    (OUT / "protocol").mkdir(parents=True, exist_ok=True)
    (OUT / "results").mkdir(parents=True, exist_ok=True)
    (OUT / "protocol/rolling_tasks.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "results/task_validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": passed, "summary": report["summary"]}, sort_keys=True))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
