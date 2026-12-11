#!/bin/bash
set -u
shopt -s nullglob
cd /home/user/polyedge
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
logs_set()   { echo rw/*.log mk/*.log nbap/*.log earn/*.log mention/*.log bo/*.log arb/*.log nflo/*.log; }
states_set() { echo rw/*_state.json mk/*_state.json nbap/*_state.json earn/*_state.json mention/*_state.json bo/*_state.json arb/*_state.json nflo/*_state.json rw/select_v14.json; }
START=$(date +%s); END=$((START + 20100))
chmod +x restart_all.sh vm/*.sh
echo "== start $(date -u +%FT%TZ)"
./restart_all.sh
last_dash=0; last_push=$(date +%s); early=0
while [ "$(date +%s)" -lt "$END" ]; do
  sleep 120
  ./restart_all.sh > /dev/null 2>&1
  now=$(date +%s)
  if (( now - last_dash >= 600 )); then python3 dash/build.py > /dev/null 2>&1 && cp dash/index.html docs/index.html; last_dash=$now; fi
  if (( now - last_push >= 1800 )); then
    last_push=$now
    git fetch -q origin main
    if ! git merge-base --is-ancestor origin/main HEAD; then echo "== new code on main, ending run early"; early=1; break; fi
    git add $(logs_set) dash/index.html docs/index.html 2>/dev/null
    git diff --cached --quiet || git commit -q -m "data $(date -u +%FT%TZ)"
    git push -q origin HEAD:main || echo "mid-run push failed"
  fi
done
echo "== ending run (early=$early) $(date -u +%FT%TZ)"
pkill -f '^python3 (rw|mk|nbap|earn|mention|bo|arb|nflo)/' ; sleep 5
git add $(logs_set) $(states_set) 2>/dev/null
git add -A paper real 2>/dev/null
git diff --cached --quiet || git commit -q -m "data+state $(date -u +%FT%TZ)"
echo "== other modified tracked files (discarded):"; git diff --name-only
git stash -q 2>/dev/null || true
for i in 1 2 3; do git pull -q --rebase -X theirs origin main && git push -q origin HEAD:main && { echo "== pushed"; break; }; sleep 5; done
# rebuild the dashboard with the template now on main (a line-merged index.html can mix two template versions)
python3 dash/build.py > /dev/null 2>&1 && cp dash/index.html docs/index.html
git add dash/index.html docs/index.html
git diff --cached --quiet || { git commit -q -m "dash $(date -u +%FT%TZ)"; git push -q origin HEAD:main || echo "dash push failed"; }
gh workflow run paper.yml --ref main || echo "dispatch failed"
echo "== done $(date -u +%FT%TZ)"

