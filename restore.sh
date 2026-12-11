#!/bin/bash
# Restore from a base64 backup file ($1) into a target folder ($2, default /home/user/polyedge).
# Paper-test processes are started by the hourly check-in, not here.
DEST="${2:-/home/user/polyedge}"
mkdir -p "$DEST" && cd "$DEST" || exit 1
base64 -d "$1" | tar xzf -
mkdir -p paper dash real data/rw_snap
pip install -q scipy pandas numpy 2>/dev/null | tail -0
echo "restored into $DEST"
