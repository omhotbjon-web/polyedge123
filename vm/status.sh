cd /home/user/polyedge
date -u
uptime
free -m
df -h /
echo "== prosesser"
ps -eo pid,rss,etime,args | grep -E 'python3 (rw|mk|nbap|earn|mention|bo|arb|nflo)/' | grep -v grep
echo "== logger"
for f in rw/hf.log rw/hf2.log rw/select_v14.log rw/snap.log mk/crypto_paper.log nbap/paper.log earn/paper.log mention/paper.log bo/paper.log arb/open_arb.log nflo/paper.log vm/restart.log; do
  [ -e "$f" ] || continue
  echo "--- $f"
  tail -n 3 "$f" | cut -c1-400
done
