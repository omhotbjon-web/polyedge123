#!/bin/bash
# FULL RESET of every paper test (Dec 10 evening, user request). Archives all states + logs, writes fresh reward selections,
# restarts everything. Usage: bash rw/full_reset.sh
set -e
cd /home/user/polyedge
A=archive/reset_$(date -u +%Y%m%d_%H%M); mkdir -p $A/rw $A/mk $A/nbap $A/earn $A/mention $A/bo $A/arb $A/nflo
for p in rw/reward_paper_ns.py rw/reward_paper_combo.py rw/reward_paper_young.py rw/reward_paper_dyn.py rw/reward_paper_v3.py rw/hf.py \
         mk/crypto_paper.py nbap/paper.py earn/paper.py mention/paper.py bo/paper.py arb/open_arb.py nflo/paper.py; do
  for pid in $(pgrep -f "python3 $p"); do kill $pid 2>/dev/null || true; done
done
sleep 3
for f in rw/reward_paper_ns_state.json rw/reward_combo_state.json rw/reward_combo_pause_state.json rw/reward_young_state.json \
         rw/reward_dyn_state.json rw/reward_v3_state.json rw/hf_state.json rw/reward_paper_ns.log rw/reward_paper_combo.log \
         rw/reward_paper_combo_pause.log rw/reward_paper_young.log rw/reward_paper_dyn.log rw/reward_paper_v3.log rw/hf.log \
         rw/replay_result.json rw/replay.log \
         mk/crypto_paper_state.json mk/crypto_paper.log nbap/paper_state.json nbap/paper.log earn/paper_state.json earn/paper.log \
         mention/paper_state.json mention/paper.log bo/paper_state.json bo/paper.log arb/open_arb_state.json arb/open_arb.log \
         nflo/paper_state.json nflo/paper.log; do
  [ -e "$f" ] && mv "$f" "$A/$f"
done
python3 rw/select_reset.py --write --reuse > rw/select_reset.log 2>&1
nohup python3 rw/reward_paper_ns.py >> rw/reward_paper_ns.log 2>&1 &
nohup python3 rw/reward_paper_combo.py >> rw/reward_paper_combo.log 2>&1 &
RW_STATE=/home/user/polyedge/rw/reward_combo_pause_state.json RW_PAUSE=6 nohup python3 rw/reward_paper_combo.py --pause >> rw/reward_paper_combo_pause.log 2>&1 &
nohup python3 rw/reward_paper_young.py >> rw/reward_paper_young.log 2>&1 &
nohup python3 rw/reward_paper_dyn.py >> rw/reward_paper_dyn.log 2>&1 &
nohup python3 rw/reward_paper_v3.py >> rw/reward_paper_v3.log 2>&1 &
for p in mk/crypto_paper nbap/paper earn/paper mention/paper bo/paper arb/open_arb nflo/paper; do nohup python3 $p.py >> $p.log 2>&1 & done
# hf starts once dyn and v3 have written their first allocation
for i in $(seq 1 60); do [ -e rw/reward_dyn_state.json ] && [ -e rw/reward_v3_state.json ] && break; sleep 5; done
nohup python3 rw/hf.py >> rw/hf.log 2>&1 &
echo "reset done, archive in $A"
