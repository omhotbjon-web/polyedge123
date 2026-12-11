#!/bin/bash
set -u
P=/home/user/polyedge; R=/home/user/repo
export PATH=/home/user/venv/bin:/usr/local/bin:/usr/bin:/bin
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/polyedge_deploy -o StrictHostKeyChecking=accept-new -o BatchMode=yes"
exec 9>/tmp/polyedge_sync.lock; flock -n 9 || exit 0
cd "$R" || exit 1
echo "== $(date -u +%FT%TZ) sync"

# 1. Pull
git pull -q --rebase -X theirs origin main || { git rebase --abort 2>/dev/null; echo "pull failed"; }

# 2. Deploy code
CH=$(rsync -a --itemize-changes --exclude-from="$R/vm/data_excludes.txt" "$R/" "$P/" | grep -E '^>f' | awk '{print $2}')
if echo "$CH" | grep -qE '\.(py|sh)$'; then
  echo "code changed: $(echo "$CH" | tr '\n' ' ')"
  pkill -f '^python3 (rw|mk|nbap|earn|mention|bo|arb|nflo)/' ; sleep 3; cd "$P" && ./restart_all.sh; cd "$R"
fi

# 3. Export data
MIN=$((10#$(date -u +%M))); HR=$((10#$(date -u +%H)))
COPIED=0
LOGS=(rw/*.log mk/*.log nbap/*.log earn/*.log mention/*.log bo/*.log arb/*.log nflo/*.log vm/*.log dash/index.html)
STATES=(rw/*_state.json mk/*_state.json nbap/*_state.json earn/*_state.json mention/*_state.json bo/*_state.json arb/*_state.json nflo/*_state.json rw/select_v14.json)
copyset() {
  local f
  for f in "$@"; do
    [ -e "$P/$f" ] && mkdir -p "$R/$(dirname "$f")" && cp -p "$P/$f" "$R/$f"
  done
}
if [ $((MIN % 30)) -lt 5 ]; then
  shopt -s nullglob
  cd "$P"
  FL=(); for g in "${LOGS[@]}"; do for f in $g; do FL+=("$f"); done; done
  copyset "${FL[@]}"
  COPIED=1
  if [ $((HR % 3)) -eq 0 ] && [ "$MIN" -lt 5 ]; then
    FS=(); for g in "${STATES[@]}"; do for f in $g; do FS+=("$f"); done; done
    copyset "${FS[@]}"
    mkdir -p "$R/paper" "$R/real"
    rsync -a "$P/paper/" "$R/paper/"
    rsync -a "$P/real/" "$R/real/"
  fi
  shopt -u nullglob
  cd "$R"
fi

# 4. Commit and push
if [ "$COPIED" = 1 ]; then
  cd "$R" && git add -A && { git diff --cached --quiet || git commit -q -m "data $(date -u +%Y-%m-%dT%H:%MZ)"; }
  git push -q origin HEAD:main || { git pull -q --rebase -X theirs origin main && git push -q origin HEAD:main; } || echo "push failed"
fi
echo "== done"
