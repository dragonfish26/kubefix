import sys
from pathlib import Path

from kubefix.algo_label_intersection import algo_label_intersection
from kubefix.main import load_manifests, dump_manifests


resources = load_manifests(Path(sys.argv[1]))
resources, _warnings, _stats = algo_label_intersection(resources)
dump_manifests(resources, Path(sys.argv[2]))
