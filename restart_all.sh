#!/bin/bash
# restart any of the 11 paper-test processes that is not running; prints count restarted
cd /home/user/polyedge; R=0
up(){ ps -eo args | grep -v grep | grep -qE "^python3 $1\$"; }
st(){ R=$((R+1)); }
for s in mk/crypto_paper nbap/paper earn/paper mention/paper bo/paper arb/open_arb nflo/paper; do
  up "$s.py" || { nohup python3 $s.py >> $s.log 2>&1 & st; }; done
up 'rw/snap.py --loop' || { nohup python3 rw/snap.py --loop >> rw/snap.log 2>&1 & st; }
up 'rw/select_v14.py --loop' || { nohup python3 rw/select_v14.py --loop >> rw/select_v14.log 2>&1 & st; }
sleep 3
up 'rw/hf.py' || { nohup python3 rw/hf.py >> rw/hf.log 2>&1 & st; }
up 'rw/hf2.py' || { nohup python3 rw/hf2.py >> rw/hf2.log 2>&1 & st; }
sleep 1
echo "restarted $R, running $(ps -eo args | grep -v grep | grep -cE '^python3 (rw|mk|nbap|earn|mention|bo|arb|nflo)/')"
