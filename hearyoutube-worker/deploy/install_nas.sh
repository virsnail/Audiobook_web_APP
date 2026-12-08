#!/bin/sh
# Run on the Mac: copy the worker to the NAS and run nas_setup.sh there.
# Usage: deploy/install_nas.sh <ssh-target> [port]     e.g. deploy/install_nas.sh admin@<NAS_IP> 22
# The .env on the NAS is not touched (create it once by hand, see .env.example).
set -eu
TARGET=${1:?ssh target}
PORT=${2:-22}
APP=/share/CACHEDEV1_DATA/projects/hearyoutube-worker
cd "$(dirname "$0")/.."
COPYFILE_DISABLE=1 tar --no-xattrs --exclude .venv --exclude work --exclude logs --exclude nltk_data --exclude tmp --exclude .env \
    --exclude __pycache__ -czf - pyproject.toml hyt_worker deploy .env.example \
  | ssh -p "$PORT" "$TARGET" "mkdir -p $APP && cd $APP && tar -xzf - && sh deploy/nas_setup.sh"
