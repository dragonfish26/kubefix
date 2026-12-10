"""Assign cluster labels to unlabeled resources when the context is unambiguous."""
import re

from kubefix.common import Warning, Stat
from kubefix.label_utils import labels, set_label, label_stat, suggest_name

CLUSTER_LABELS_UNIQUE = [
    "app.kubernetes.io/instance",
    "helm.sh/chart",
    "app.kubernetes.io/name",
]

INSTANCE_LABEL = "app.kubernetes.io/instance"
CHART_LABEL = "helm.sh/chart"
NAME_LABEL = "app.kubernetes.io/name"

DEFAULT_NAME = "suggested_label"

MAX_LABEL_LENGTH = 63
VERSION_SUFFIX = "-x.y.z"
# A version at the end of a chart value: "-x.y.z" or "-<number>.<number>.<number>".
VERSION_AT_END = re.compile(r"-(x\.y\.z|\d+\.\d+\.\d+)$")


def _has_label(resources, label):
    """Check if the label exists in the manifest"""
    return any(label in labels(r) for r in resources)


def _values(resources, label):
    """Distinct values of a label in the manifest, sorted."""
    return sorted({labels(r)[label] for r in resources if label in labels(r)})


def _set_on_all(resources, label, value, stats):
    "Update all resources with the given label and value and update stats accordingly."
    for resource in resources:
        set_label(resource, label, value)
        stats.append(label_stat(resource))


def algo_name_cluster_labels(resources):
    """Name the chart and instance labels when no resource of the manifest has them.

    1. Chart: common name of the "app.kubernetes.io/name" labels, plus "-x.y.z"
       (the name is trimmed so the whole value fits in 63 chars).
    2. Instance: common name of the chart labels, after removing
       "-x.y.z" or "-number.number.number" at the end of each.

    The common name is the longest common substring (see suggest_name),
    or DEFAULT_NAME with a warning when there is none.
    The "app.kubernetes.io/name" label itself is never added.

    Args:
        resources: list of Kubernetes resources (dicts).

    Returns:
        A tuple (resources, warnings, stats).
    """
    warnings: list[Warning] = []
    stats: list[Stat] = []

    if not resources:
        return resources, warnings, stats

    # 1. Chart
    if not _has_label(resources, CHART_LABEL):
        names = _values(resources, NAME_LABEL)
        chart = suggest_name(names, DEFAULT_NAME, warnings,
                             resource_kind="Manifest", resource_name=",".join(names) or "?")
        chart = chart[:MAX_LABEL_LENGTH - len(VERSION_SUFFIX)].rstrip("-_.") + VERSION_SUFFIX
        _set_on_all(resources, CHART_LABEL, chart, stats)

    # 2. Instance
    if not _has_label(resources, INSTANCE_LABEL):
        names = sorted({VERSION_AT_END.sub("", c) for c in _values(resources, CHART_LABEL)})
        instance = suggest_name(names, DEFAULT_NAME, warnings,
                                resource_kind="Manifest", resource_name=",".join(names) or "?")
        _set_on_all(resources, INSTANCE_LABEL, instance, stats)

    return resources, warnings, stats


def algo_assign_unique_cluster_labels(resources):
    """Assign unambiguous cluster labels to resources that are missing them.

    Scans all resources to find cluster labels (instance, chart, name)
    that have exactly one distinct value across the whole manifest. Those are
    considered unambiguous.

    For each resource, we add these labels if they don't have them.

    Resources with no cluster labels at all receive all unambiguous labels.

    Cluster labels that no resource has are first named by
    algo_name_cluster_labels, so they become unique too.

    Args:
        resources: list of Kubernetes resources (dicts).

    Returns:
        A tuple (resources, warnings, stats).
    """
    resources, warnings, stats = algo_name_cluster_labels(resources)

    # 1. For each cluster label, find the set of distinct values.
    unique_values = {}
    for label in CLUSTER_LABELS_UNIQUE:
        values = set()
        for resource in resources:
            labels = resource.get("metadata", {}).get("labels") or {}
            if label in labels:
                values.add(labels[label])
        # keep only labels that have exactly one distinct value across the app.
        if len(values) == 1:
            unique_values[label] = next(iter(values))

    if not unique_values:
        return resources, warnings, stats  # no unique clusters

    # 2. For each resource, add any unique label it doesn't already have
    for resource in resources:
        label_change_count = 0 #counter for stat

        metadata = resource.setdefault("metadata", {})
        labels = metadata.get("labels") or {}

        to_assign = {
            label: value
            for label, value in unique_values.items()
            if label not in labels
        }

        if not to_assign:
            continue

        label_change_count += len(to_assign)

        if not metadata.get("labels"):
            metadata["labels"] = {}
        metadata["labels"].update(to_assign)

        warnings.append(Warning(
            resource_kind=resource.get("kind", "?"),
            resource_name=metadata.get("name", "?"),
            message=f"Assigned unique cluster labels {to_assign}.",
        ))

        stats.append(Stat(
                    resource_kind=resource.get("kind", "?"),
                    resource_name=resource.get("metadata", {}).get("name", "?"),
                    changed_labels=label_change_count
                ))

    return resources, warnings, stats
