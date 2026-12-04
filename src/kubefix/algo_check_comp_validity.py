"""Check, group by group, that a component value has a workload; delete the label if not.

A group is the set of resources sharing the same values for the cluster labels
above the component (every label stronger than the component in LABEL_HIERARCHY). A missing label counts as None.
"""

from kubefix.common import Warning, Stat, LABEL_HIERARCHY
from kubefix.label_utils import labels, label_stat, is_workload

COMPONENT_LABEL = "app.kubernetes.io/component"

# Labels stronger than the component in the hierarchy: they define the group.
GROUP_LABELS = LABEL_HIERARCHY[:LABEL_HIERARCHY.index(COMPONENT_LABEL)]


def _group_key(resource):
    """Values of the cluster labels above the component label (None if missing)."""
    r_labels = labels(resource)
    return tuple(r_labels.get(label) for label in GROUP_LABELS)


def _comp_has_workload(gk, cv, resources):
    """True if at least one workload of group gk has the component value cv."""
    return any(
        is_workload(r)
        and _group_key(r) == gk
        and labels(r).get(COMPONENT_LABEL) == cv
        for r in resources
    )


def algo_check_comp_validity(resources):
    """Remove component labels whose value is not carried by any workload of the same group.

    A K8s component is meant to group a workload with the resources around it.
    Within a group (same instance/chart/name labels), a component value with no
    workload is meaningless: the label is deleted from every resource of that
    group that has that value.

    Args:
        resources: list of Kubernetes resources (dicts).

    Returns:
        A tuple (resources, warnings, stats).
    """
    warnings: list[Warning] = []
    stats: list[Stat] = []

    # 1. Find the distinct (group, component value) pairs.
    pairs = {(_group_key(r), labels(r)[COMPONENT_LABEL])
             for r in resources if COMPONENT_LABEL in labels(r)}
    if not pairs:
        return resources, warnings, stats  # no component label

    # 2. Keep the pairs that have no workload.
    invalid = {(gk, cv) for (gk, cv) in pairs if not _comp_has_workload(gk, cv, resources)}

    # 3. Delete the label from each resource whose (group, value) is invalid.
    for resource in resources:
        resource_labels = labels(resource)
        cv = resource_labels.get(COMPONENT_LABEL)
        if (_group_key(resource), cv) in invalid:
            del resource_labels[COMPONENT_LABEL]
            stats.append(label_stat(resource))

    for gk, cv in sorted(invalid, key=str):
        group = ", ".join(
            f"{k}={v}" for k, v in zip(GROUP_LABELS, gk) if v is not None
        ) or "no cluster labels"
        warnings.append(Warning(
            resource_kind="Component",
            resource_name=cv,
            message=f"no workload of group ({group}) has {COMPONENT_LABEL}={cv}, label removed",
        ))

    return resources, warnings, stats
