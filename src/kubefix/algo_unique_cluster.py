"""Assign cluster labels to unlabeled resources when the context is unambiguous."""
from kubefix.common import Warning, Stat
from kubefix.label_utils import labels, set_label, label_stat, suggest_name

CLUSTER_LABELS_UNIQUE = [
    "app.kubernetes.io/instance",
    "helm.sh/chart",
    "app.kubernetes.io/name",
]

DEFAULT_NAME = "suggested_label"


def algo_name_cluster_labels(resources):
    """For the instance and chart labels, if no resource of the manifest has the label,
    give every resource that label with the same value. The name label is never added.

    Labels are named bottom-up (chart, then instance), each from the
    longest common substring of the values of the label one level below it
    (name for chart, chart for instance), or DEFAULT_NAME (with a warning)
    if there are none or the common substring is too short.

    Args:
        resources: list of Kubernetes resources (dicts).

    Returns:
        A tuple (resources, warnings, stats).
    """
    warnings: list[Warning] = []
    stats: list[Stat] = []

    if not resources:
        return resources, warnings, stats

    pairs = zip(CLUSTER_LABELS_UNIQUE[:-1], CLUSTER_LABELS_UNIQUE[1:])  # (instance, chart), (chart, name)
    for label, source in reversed(list(pairs)):
        if any(label in labels(r) for r in resources):
            continue

        picked_names = sorted({labels(r)[source] for r in resources if source in labels(r)})
        value = suggest_name(picked_names, DEFAULT_NAME, warnings,
                             resource_kind="Manifest", resource_name=",".join(picked_names) or "?")

        for resource in resources:
            set_label(resource, label, value)
            stats.append(label_stat(resource))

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
