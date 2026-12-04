#!/usr/bin/env python3
"""Build the Markdown stats report from a kubefix stats CSV. See README.md.

Usage: report.py data.csv > diagrams_stats.md
"""
import csv
import sys
from collections import defaultdict

ALGOS = [
    "algo_normalize_labels",
    "algo_check_comp_validity",
    "algo_label_intersection",
    "algo_proximity_labels",
    "algo_unique_cluster",
    "algo_name_component",
    "algo_mark_isolated",
]


def load_rows(csv_path):
    with open(csv_path, newline="") as f:
        return list(csv.DictReader(f))


def main_table(rows):
    by_diagram = {}
    for row in rows:
        by_diagram.setdefault(row["diagram"], {})[row["algo"]] = row

    lines = [
        "Resources touched per algo, and total resources, for each diagram.\n",
        "| Diagram | " + " | ".join(ALGOS) + " | Total resources |",
        "|---------|" + "|".join(["------------"] * len(ALGOS)) + "|------------------|",
    ]
    for diagram, algo_rows in by_diagram.items():
        total = next(iter(algo_rows.values()))["total_resources"]
        touched = [algo_rows[algo]["resources_touched"] for algo in ALGOS]
        lines.append(f"| {diagram} | " + " | ".join(touched) + f" | {total} |")
    return "\n".join(lines)


def summary_table(rows):
    by_diagram = {}
    touched_pct_by_algo = defaultdict(list)
    used_by_algo = defaultdict(list)
    for row in rows:
        by_diagram.setdefault(row["diagram"], {})[row["algo"]] = row
        total = int(row["total_resources"])
        touched = int(row["resources_touched"])
        touched_pct_by_algo[row["algo"]].append(100 * touched / total if total else 0)
        used_by_algo[row["algo"]].append(1 if touched > 0 else 0)

    for algo_rows in by_diagram.values():
        unused = all(int(algo_rows[algo]["resources_touched"]) == 0 for algo in ALGOS)
        used_by_algo["none"].append(1 if unused else 0)

    lines = [
        "# Summary\n",
        "| Algo | Resources touched % mean | Used by % manifests |",
        "|------|--------------------------|---------------------|",
    ]
    for algo in ALGOS + ["none"]:
        touched_pcts = touched_pct_by_algo[algo]
        touched_cell = f"{sum(touched_pcts) / len(touched_pcts):.1f}%" if touched_pcts else "-"
        used = used_by_algo[algo]
        used_pct = 100 * sum(used) / len(used)
        lines.append(f"| {algo} | {touched_cell} | {used_pct:.1f}% |")
    return "\n".join(lines)


def main(csv_path):
    rows = load_rows(csv_path)
    print("# Kubefix diagram stats\n")
    print(main_table(rows))
    print()
    print(summary_table(rows))


if __name__ == "__main__":
    main(sys.argv[1])
