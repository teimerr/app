#!/usr/bin/env bash
# Prints the server's version, the one place it is set: apps/server/pyproject.toml
# (decision 0032). CI and the release workflow compare images and tags with it.
set -euo pipefail

python3 -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["project"]["version"])' \
  "$(dirname "$0")/../apps/server/pyproject.toml"
