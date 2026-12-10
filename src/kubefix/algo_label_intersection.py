"""Label intersection."""

from collections import defaultdict
from kubefix.edges import compute_rid, create_new_nodes, process_edges
from kubefix.edges.helpers import query_path

from kubefix.common import Warning, Stat
from kubefix.label_utils import DEFAULT_CONFIG_PATH, load_config, cluster_label_keys as _cluster_label_keys, can_be_assigned


def _build_parent_and_child_maps(edges):
    """parent_map[to_id]  = list of rids pointing AT to_id
       child_map[from_id] = list of rids that from_id points TO"""
    parent_map = defaultdict(list)
    child_map = defaultdict(list)
    for from_id, to_id, _kind in edges:
        parent_map[to_id].append(from_id)
        child_map[from_id].append(to_id)
    return parent_map, child_map


def _get_intersection(rid, related_map, resources_by_rid, cluster_label_keys):
    """Intersection of cluster-labels across the related resources."""
    related_ids = related_map.get(rid, [])
    if not related_ids:
        return None

    label_sets = []
    for related_rid in related_ids:
        related = resources_by_rid.get(related_rid)
        if related is None:
            continue
        labels = query_path(related, "metadata.labels", {}) or {}
        cluster_labels = {k: v for k, v in labels.items() if k in cluster_label_keys}
        label_sets.append(set(cluster_labels.items()))

    if not label_sets:
        return None
    return dict(set.intersection(*label_sets))


def _assign(resource, intersection, cluster_label_keys):
    """Write the intersection labels onto the resource. 
    Returns True if a change was made."""
    if not intersection:
        return False, 0
    # if not can_be_assigned2(resource, intersection, cluster_label_keys):
    #     return False, 0
    assignable = can_be_assigned(resource, intersection)
    if not assignable:
        return False, 0

    labels = query_path(resource, "metadata.labels")
    if not isinstance(labels, dict):
        labels = {}
        if "metadata" not in resource:
            resource["metadata"] = {}
        resource["metadata"]["labels"] = labels

    # count only keys that are actually new or changing, before overwriting them
    label_change_count = sum(1 for k, v in assignable.items() if labels.get(k) != v)

    labels.update(assignable)
    return True, label_change_count


def algo_label_intersection(resources, config_path=None):
    """Pull resources into stronger clusters by copying labels that all
    their parents (or all their children) have in common.

    `resources` is the list loaded by main.py. We compute edges with the
    edges package, build parent/child maps, then mutate labels in place.

    Returns (resources, warnings).
    """
    config_path = config_path or DEFAULT_CONFIG_PATH
    config = load_config(config_path)
    cluster_label_keys = _cluster_label_keys(config)

    # Build {rid: resource} so the edges code can resolve targets. Same
    # objects as in `resources` (by reference), so mutations propagate.
    resources_by_rid = {compute_rid(r, config): r for r in resources}

    # Synthesise PVCs etc, then compute edges.
    create_new_nodes(resources_by_rid, config)
    edges = process_edges(resources_by_rid, config)

    parent_map, child_map = _build_parent_and_child_maps(edges)

    warnings: list[Warning] = []

    # rid -> total labels changed across both passes, so a resource touched
    # by both parent_map and child_map still gets a single Stat entry.
    changed_labels_by_rid: dict[str, int] = {}

    # Two passes : parents pull children, then
    # children pull parents.
    for related_map in (parent_map, child_map):
        for resource in resources:
            rid = compute_rid(resource, config)
            inter = _get_intersection(
                rid, related_map, resources_by_rid, cluster_label_keys
            )
            if not inter:
                continue
            changed, count = _assign(resource, inter, cluster_label_keys)
            if changed and count > 0:
                changed_labels_by_rid[rid] = changed_labels_by_rid.get(rid, 0) + count

    stats = [
        Stat(
            resource_kind=resources_by_rid[rid].get("kind", "?"),
            resource_name=query_path(resources_by_rid[rid], "metadata.name", "?"),
            changed_labels=count,
        )
        for rid, count in changed_labels_by_rid.items()
    ]

    return resources, warnings, stats