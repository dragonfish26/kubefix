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


def summary_table(rows, title="Summary"):
    """Return a Markdown table summarizing each algo across the diagrams in rows.

    rows: the stats CSV as returned by load_rows(), a list of dicts with the keys
    "diagram", "algo", "resources_touched" and "total_resources". Each dict is the
    result of one algo on one diagram, so a diagram has one dict per algo in ALGOS.
    title: the heading printed above the table.

    Columns of the returned table:

    - Resources touched % mean: for each diagram, 100 * resources_touched / total_resources 
    (0 if the diagram has no resources), then averaged over diagrams. 
    Every diagram weighs the same, whatever its size, and diagrams the algo did not touch count as 0%.
    - Used by % manifests: percentage of diagrams where the algo touched at least one resource.

    The extra "none" row gives the percentage of diagrams that no algo touched;
    its mean is not applicable ("-").
    """
    by_diagram = {}
    touched_pct_by_algo = defaultdict(list)
    used_by_algo = defaultdict(list)
    for row in rows:
        by_diagram.setdefault(row["diagram"], {})[row["algo"]] = row
        total = int(row["total_resources"])
        touched = int(row["resources_touched"])
        # touched_pct_by_algo : {algo name : list of floats or % of resources touched in each diagram}
        touched_pct_by_algo[row["algo"]].append(100 * touched / total if total else 0)
        # used_by_algo : {algo name : list of 1/0 for each diagram}
        used_by_algo[row["algo"]].append(1 if touched > 0 else 0)

    # loop diagram by diagram
    for algo_rows in by_diagram.values():
        # check if no algo touched anything in the current diagram
        unused = all(int(algo_rows[algo]["resources_touched"]) == 0 for algo in ALGOS)
        used_by_algo["none"].append(1 if unused else 0)

    lines = [
        f"# {title}\n",
        "| Algo | Resources touched % mean | Used by % manifests |",
        "|------|--------------------------|---------------------|",
    ]
    for algo in ALGOS + ["none"]:
        touched_pcts = touched_pct_by_algo[algo] # list of floats for the algo (floats = % of resources touched)
        touched_cell = f"{sum(touched_pcts) / len(touched_pcts):.1f}%" if touched_pcts else "-"

        used = used_by_algo[algo] # holds one 1 (used) or 0 (not used) per diagram
        used_pct = 100 * sum(used) / len(used)
        lines.append(f"| {algo} | {touched_cell} | {used_pct:.1f}% |")
    return "\n".join(lines)


def main(csv_path):
    rows = load_rows(csv_path)
    print("# Kubefix diagram stats\n")
    print(main_table(rows))
    print()
    print(summary_table(rows))
    print()
    # same stats, without the empty manifests (those with no resources)
    non_empty_rows = [row for row in rows if int(row["total_resources"]) > 0]
    print(summary_table(non_empty_rows, "Summary (non-empty manifests)"))


if __name__ == "__main__":
    main(sys.argv[1])
