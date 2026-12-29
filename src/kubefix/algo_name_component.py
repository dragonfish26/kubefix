"""Name/extend a component for connected resources of the same cluster."""

from kubefix.edges import compute_rid, create_new_nodes, process_edges

from kubefix.algo_add_proximity_labels import _build_adjacency
from kubefix.common import Warning, Stat, LABEL_HIERARCHY
from kubefix.label_utils import (
    _MAX_LABEL_VALUE_LENGTH, DEFAULT_CONFIG_PATH, load_config, cluster_label_keys as _cluster_label_keys,
    labels as _labels, set_label, label_stat, suggest_name, is_workload,
)

COMPONENT_LABEL = "app.kubernetes.io/component"
APPLICATION_LABEL = "app.kubernetes.io/name"

# The application label and every stronger label: they define an application cluster.
APPLICATION_GROUP_LABELS = LABEL_HIERARCHY[:LABEL_HIERARCHY.index(APPLICATION_LABEL) + 1]

DEFAULT_COMPONENT_NAME = "suggested_component"


def _cluster_labels(resource, cluster_label_keys):
    """Returns the cluster labels of a resource."""
    return {k: v for k, v in _labels(resource).items() if k in cluster_label_keys}


def _name_component(members, warnings):
    """Component name for members: the longest common substring of their names,
    or DEFAULT_COMPONENT_NAME (with a warning) when it is too short."""
    names = [(r.get("metadata") or {}).get("name") or "" for r in members]
    return suggest_name(names, DEFAULT_COMPONENT_NAME, warnings,
                        resource_kind=members[0].get("kind", "?"), resource_name=names[0])


def _connected_components(rids, adj):
    """Returns a list of connected components (each a set of rids), found by BFS."""
    seen = set()
    components = []
    for start in rids:
        if start in seen:
            continue
        component = set()
        queue = [start]
        seen.add(start)
        while queue:
            rid = queue.pop()
            component.add(rid)
            for neighbour in adj.get(rid, ()):
                if neighbour not in seen:
                    seen.add(neighbour)
                    queue.append(neighbour)
        components.append(component)
    return components


def _application_key(resource):
    """Values of the K8s application label and of every stronger label (None if missing)."""
    r_labels = _labels(resource)
    return tuple(r_labels.get(label) for label in APPLICATION_GROUP_LABELS)


def _make_unique(value, used):
    """Return value, with a -2, -3... suffix if it is already in used."""
    candidate = value
    n = 2
    while candidate in used:
        suffix = f"-{n}"
        candidate = value[:_MAX_LABEL_VALUE_LENGTH - len(suffix)] + suffix
        n += 1
    return candidate


def _component_within_application(resources_by_rid, output_rids, adj, warnings):
    """Extend or create component labels within each K8s application cluster.

    Resources are in the same application cluster if they have the application label
    and share the same values for it and for every stronger label of LABEL_HIERARCHY
    (instance, release, chart...). A missing stronger label counts as None.

    Each cluster is split into connected components, using only the edges between its
    own resources. For each connected component (possibly a single resource):
      - if exactly one component label value is used, give it to the resources that lack one;
      - if none is used and at least one resource is a workload, give them all a new
        component label named after the longest common substring of their names, made
        unique within the cluster;
      - otherwise (several values, or no workload), do nothing.

    Returns the list of stats for the labelled resources.
    """
    clusters = {}
    for rid, resource in resources_by_rid.items():
        if rid in output_rids and APPLICATION_LABEL in _labels(resource):
            clusters.setdefault(_application_key(resource), []).append(rid)

    stats = []
    #loop over app clusters
    for cluster_rids in clusters.values():
        # component values already used in the cluster: a new name must differ from them
        used_values = {_labels(resources_by_rid[rid]).get(COMPONENT_LABEL) for rid in cluster_rids}

        # keep only the edges between resources of the cluster
        cluster_adj = {rid: adj.get(rid, set()) & set(cluster_rids) for rid in cluster_rids}

        # loop over connected components within the cluster
        for component in _connected_components(cluster_rids, cluster_adj):
            # skip single resources 
            # if len(component) < 2:
            #     continue

            members = [resources_by_rid[rid] for rid in cluster_rids if rid in component]
            values = {_labels(r)[COMPONENT_LABEL] for r in members if COMPONENT_LABEL in _labels(r)}
            if len(values) == 1:
                # one existing component: extend it to the members that lack it
                value = next(iter(values))
            elif not values and any(is_workload(r) for r in members):
                # no component yet: name a new one, only if it contains a workload
                value = _make_unique(_name_component(members, warnings), used_values)
                used_values.add(value)
            else:
                # several components (ambiguous), or no workload: do nothing
                continue

            for resource in members:
                if COMPONENT_LABEL in _labels(resource):
                    continue
                set_label(resource, COMPONENT_LABEL, value)
                stats.append(label_stat(resource))
    return stats


def algo_name_component(resources, config_path=None):
    """For each connected component whose resources all share the same cluster-labels, none has a component label
    and at least one is a workload, give them all a component label named after the longest common substring of their names.

    Single-resource components are skipped in this first step. Synthesised nodes take part in the connectivity but are not checked, named or labelled.

    Then, for each connected component within a K8s application cluster (same application label and same stronger labels),
    the single component label value used is given to the remaining resources, or, if none is used and one of them is a workload,
    a new component is named for all of them (see _component_within_application). A workload alone in its connected component
    is named too.

    Args:
        resources: list of Kubernetes resources (dicts).

    Returns:
        A tuple (resources, warnings, stats).
    """
    config_path = config_path or DEFAULT_CONFIG_PATH
    config = load_config(config_path)
    cluster_label_keys = _cluster_label_keys(config)

    # Same objects as in `resources` (by reference), so mutations propagate.
    resources_by_rid = {compute_rid(r, config): r for r in resources}
    output_rids = set(resources_by_rid)

    create_new_nodes(resources_by_rid, config)
    edges = process_edges(resources_by_rid, config)

    adj = _build_adjacency(edges)

    warnings: list[Warning] = []
    stats: list[Stat] = []

    for component in _connected_components(list(resources_by_rid), adj):
        members = [resources_by_rid[rid] for rid in component if rid in output_rids]
        if len(members) < 2:
            continue

        # all resources must be in the same clusters.
        cluster_labels = _cluster_labels(members[0], cluster_label_keys)
        if any(_cluster_labels(r, cluster_label_keys) != cluster_labels for r in members[1:]):
            continue

        # none of them has a component label yet.
        if COMPONENT_LABEL in cluster_labels:
            continue

        # a new component must contain at least one workload.
        if not any(is_workload(r) for r in members):
            continue

        value = _name_component(members, warnings)
        for resource in members:
            set_label(resource, COMPONENT_LABEL, value)
            stats.append(label_stat(resource))

    stats.extend(_component_within_application(resources_by_rid, output_rids, adj, warnings))

    return resources, warnings, stats
