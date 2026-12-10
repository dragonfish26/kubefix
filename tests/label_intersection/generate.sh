#!/bin/bash
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PY="$ROOT/.venv/bin/python"
KD="$ROOT/.venv/bin/kube-diagrams"
KDC="$ROOT/src/kubefix/kubefix.kdc"

cd "$HERE"
mkdir -p before after

content="| Name | Before | After |\n| :---: | :---: | :---: |\n"
for manifest in $(ls manifests/*.yaml | sort -V)
do
  name=$(basename "$manifest" .yaml)
  echo "$name"
  PYTHONPATH="$ROOT/src" "$PY" run_algo.py "$manifest" "after/$name.yaml"
  "$KD" --without-namespace "$manifest" -o "before/$name" -c "$KDC" > /dev/null
  "$KD" --without-namespace "after/$name.yaml" -o "after/$name" -c "$KDC" > /dev/null
  content+="| ${name} | ![${name}](before/${name}.png) | ![${name}](after/${name}.png) |\n"
done
echo -e "$content" > results.md
echo "results.md generated."
