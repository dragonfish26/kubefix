"""Helpers shared by the algos: config loading, label access and label naming."""

import re
from pathlib import Path

import yaml

from kubefix.edges.helpers import query_path
from kubefix.common import Warning, Stat, LABEL_HIERARCHY, WORKLOADS


# Default location of the edges config.
DEFAULT_CONFIG_PATH = Path(__file__).parent / "edges" / "kubefix.yaml"

# Below this length a suggested name is meaningless, so a default is used instead.
MIN_NAME_LENGTH = 3

_MAX_LABEL_VALUE_LENGTH = 63
_INVALID_LABEL_CHARS = re.compile(r"[^A-Za-z0-9_.-]")


# config

def load_config(config_path=None):
    with open(config_path or DEFAULT_CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def cluster_label_keys(config):
    """Labels that map to clusters in kubefix.yaml.
    Falls back to LABEL_HIERARCHY if the config has no clusters section."""
    keys = [c.get("label") for c in config.get("clusters", []) if "label" in c]
    return keys if keys else list(LABEL_HIERARCHY)


# label access

def labels(resource):
    """Returns the labels of a resource ({} if none)."""
    result = query_path(resource, "metadata.labels", {}) or {}
    return result if isinstance(result, dict) else {}


def set_label(resource, key, value):
    """Set a label of a resource, creating metadata.labels if needed."""
    current = query_path(resource, "metadata.labels")
    if not isinstance(current, dict):
        current = {}
        if not isinstance(resource.get("metadata"), dict):
            resource["metadata"] = {}
        resource["metadata"]["labels"] = current
    current[key] = value


# label hierarchy

_LABEL_TO_INDEX = {label: i for i, label in enumerate(LABEL_HIERARCHY)}


def has_label_keys(resource, new_labels, cluster_label_keys):
    """True if the resource already has every key of `new_labels` set 
    as one of its cluster-labels."""
    resource_cluster_keys = {k for k in labels(resource) if k in cluster_label_keys}
    return set(new_labels.keys()).issubset(resource_cluster_keys)


def can_be_assigned_old(resource, new_labels, cluster_label_keys):
    """Check label-hierarchy rules before assigning `new_labels` (a dict)
    to the resource.

    Label hierarchy (LABEL_HIERARCHY in common.py), strongest first 
    a lower index means a stronger label:

        0  app.kubernetes.io/instance   (strongest)
        1  release
        2  helm.sh/chart
        3  chart
        4  app.kubernetes.io/name
        5  app
        6  tier
        7  app.kubernetes.io/component
        8  service
        9  helm.sh/hook                 (weakest)

    Labels not in this list are ignored by the hierarchy checks.

    Two ways to allow:

    Case 1: the resource's cluster-labels are a subset of new_labels
            (same keys, same values), and the extra labels are all
            WEAKER than what the resource already has.
    Case 2: the resource's strongest label is not stronger than the
            weakest of new_labels. 

    Returns False if the resource already has these label keys 
    (no point assigning) or if neither case applies.
    """
    if has_label_keys(resource, new_labels, cluster_label_keys):
        return False

    resource_labels = {k: v for k, v in labels(resource).items() if k in cluster_label_keys}

    resource_label_indices = sorted(
        _LABEL_TO_INDEX[l] for l in resource_labels if l in _LABEL_TO_INDEX
    )
    new_label_indices = sorted(
        _LABEL_TO_INDEX[l] for l in new_labels if l in _LABEL_TO_INDEX
    )

    if not resource_label_indices:
        return True

    # Case 1
    new_items = set(new_labels.items())
    resource_items = set(resource_labels.items())
    if resource_items.issubset(new_items):
        extras = new_items - resource_items
        extra_indices = [_LABEL_TO_INDEX[k] for k, _ in extras if k in _LABEL_TO_INDEX]
        if all(idx > max(resource_label_indices) for idx in extra_indices):
            return True

    # Case 2
    if not new_label_indices:
        return True
    resource_strongest = resource_label_indices[0]
    new_weakest = new_label_indices[-1]
    if resource_strongest < new_weakest:
        return False

    return True

def _ranks(label_dict):
    """Hierarchy indices of the labels (lower = stronger), sorted.

    Label hierarchy (LABEL_HIERARCHY in common.py), strongest first 
    a lower index means a stronger label:

        0  app.kubernetes.io/instance   (strongest)
        1  release
        2  helm.sh/chart
        3  chart
        4  app.kubernetes.io/name
        5  app
        6  tier
        7  app.kubernetes.io/component
        8  service
        9  helm.sh/hook                 (weakest)

    
    Labels outside LABEL_HIERARCHY have no rank and are left out."""
    return sorted(_LABEL_TO_INDEX[k] for k in label_dict if k in _LABEL_TO_INDEX)


def can_be_assigned(resource, new_labels):
    """Labels of `new_labels` (a dict) that may be assigned to the resource,
    following the label hierarchy 
    (see _ranks for the order: a lower index in LABEL_HIERARCHY means a stronger label).

    Only cluster-labels, in other words, labels of LABEL_HIERARCHY, are considered, on both sides. 
    Any other label is ignored: a resource with only non-cluster 
    labels is treated as having no labels, and a non-cluster label is never assigned.

    Common labels = labels with the same key AND the same value on both sides. 
    They are removed from both sides, then among the labels left:
        - the resource has no label left -> assign all the new labels left.
        - otherwise -> assign only the new labels left that are STRICTLY
          stronger than every label left on the resource.
    (With no common labels, nothing is removed: all labels are compared.)

    Algo never overwrites for an existing label: a key on both sides with different
    values is not common, so it stays on both sides. It cannot be strictly
    stronger than itself, so it is never assigned and the resource keeps
    its value.

    Returns {} if nothing can be assigned.
    """
    new_labels = {k: v for k, v in new_labels.items() if k in _LABEL_TO_INDEX}
    resource_labels = {k: v for k, v in labels(resource).items() if k in _LABEL_TO_INDEX}

    common = {k: v for k, v in new_labels.items() if resource_labels.get(k) == v}
    new_rest = {k: v for k, v in new_labels.items() if k not in common}
    resource_rest = {k: v for k, v in resource_labels.items() if k not in common}

    if not new_rest:
        return {}
    if not resource_rest:
        return new_rest

    resource_strongest = _ranks(resource_rest)[0]
    return {k: v for k, v in new_rest.items() if _LABEL_TO_INDEX[k] < resource_strongest}


def is_workload(resource):
    """True if the resource is a workload (Deployment, StatefulSet, ...)."""
    return resource.get("kind") in WORKLOADS


def label_stat(resource, changed_labels=1):
    return Stat(
        resource_kind=resource.get("kind", "?"),
        resource_name=query_path(resource, "metadata.name", "?"),
        changed_labels=changed_labels,
    )


# naming

def longest_common_substring(names):
    """Longest continuous string present in every name ("" if no names).
    Ties go to the leftmost one in the shortest name."""
    if not names:
        return ""
    shortest = min(names, key=lambda n: (len(n), n))
    for length in range(len(shortest), 0, -1):
        for start in range(len(shortest) - length + 1):
            candidate = shortest[start:start + length]
            if all(candidate in name for name in names):
                return candidate
    return ""


def to_label_value(s):
    """Make s a valid label value: replace invalid chars by -,
    cut to max number of chars, strip non-alphanumeric chars at both ends."""
    s = _INVALID_LABEL_CHARS.sub("-", s)[:_MAX_LABEL_VALUE_LENGTH]
    return s.strip("-_.")


def suggest_name(names, default, warnings, resource_kind, resource_name):
    """Label value from the longest common substring of names, or default
    (with a warning attached to resource_kind/resource_name) when it is too short."""
    value = to_label_value(longest_common_substring(names))
    if len(value) < MIN_NAME_LENGTH:
        warnings.append(Warning(
            resource_kind=resource_kind,
            resource_name=resource_name,
            message=f"No common name for {sorted(names)}; using default '{default}'.",
        ))
        value = default
    return value
