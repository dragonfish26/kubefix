from dataclasses import dataclass

@dataclass
class Warning:
    resource_kind: str
    resource_name: str
    message: str

@dataclass
# A dataclass to keep track of label changes for one resource
class Stat:
    resource_kind: str
    resource_name: str
    changed_labels : int

# Cluster labels in order of strength (strongest first).
# Lower index = stronger cluster.
LABEL_HIERARCHY = [
    "app.kubernetes.io/instance",
    "release",
    "helm.sh/chart",
    "chart",
    "app.kubernetes.io/name",
    "app",
    "tier",
    "app.kubernetes.io/component",
    "service",
    "helm.sh/hook",
]

WORKLOADS = [
    "Deployment",
    "StatefulSet",
    "DaemonSet",
    "Job",
    "CronJob",
    "Pod",
]