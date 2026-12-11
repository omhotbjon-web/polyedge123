#!/bin/bash
set -e
REPO="${1:?Bruk: bash vm_setup.sh brukernavn/repo}"
HERE=$(pwd)

echo "== 1/9 Installerer pakker"
sudo DEBIAN_FRONTEND=noninteractive apt-get update -y && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip iptables-persistent curl git rsync

echo "== 2/9 Python-miljø"
sudo mkdir -p /home/user && sudo chown "$USER":"$USER" /home/user
python3 -m venv /home/user/venv && /home/user/venv/bin/pip install -q --upgrade pip && /home/user/venv/bin/pip install -q numpy pandas scipy numba websocket-client requests

echo "== 3/9 GitHub-nøkkel"
mkdir -p ~/.ssh && chmod 700 ~/.ssh
if [ ! -e ~/.ssh/polyedge_deploy ]; then
  ssh-keygen -t ed25519 -N "" -f ~/.ssh/polyedge_deploy -C polyedge-vm -q
fi
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/polyedge_deploy -o StrictHostKeyChecking=accept-new -o BatchMode=yes"
until git ls-remote "git@github.com:$REPO.git" >/dev/null 2>&1; do
  echo ""
  echo "Legg inn denne nøkkelen på GitHub:"
  echo "  1) Åpne https://github.com/$REPO/settings/keys/new"
  echo "  2) Title: oracle-vm   Key: lim inn linjen under"
  echo "  3) Kryss av «Allow write access» og trykk «Add key»"
  echo ""
  cat ~/.ssh/polyedge_deploy.pub
  echo ""
  read -r -p "Trykk Enter når nøkkelen er lagt inn ... " _ </dev/tty
done
echo "GitHub-tilgang OK"

echo "== 4/9 Kloner repo"
if [ ! -e /home/user/repo/.git ]; then
  git clone -q "git@github.com:$REPO.git" /home/user/repo
fi
git -C /home/user/repo config user.name polyedge-vm
git -C /home/user/repo config user.email vm@polyedge.invalid
git -C /home/user/repo config pull.rebase true

echo "== 5/9 Prosjektmappe"
mkdir -p /home/user/polyedge && rsync -a --exclude .git/ /home/user/repo/ /home/user/polyedge/
tar xzf "$HERE/bootstrap.tgz" -C /home/user/polyedge
mkdir -p /home/user/polyedge/{paper,dash,real,data/rw_snap,data/replay,vm}
chmod +x /home/user/polyedge/vm/*.sh /home/user/polyedge/restart_all.sh

echo "== 6/9 Webmappe og token"
mkdir -p /home/user/www
[ -e /home/user/www/.token ] || head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n' > /home/user/www/.token
TOKEN=$(cat /home/user/www/.token)
mkdir -p /home/user/www/$TOKEN
echo '<!DOCTYPE html><title>ok</title>ok' > /home/user/www/index.html

echo "== 7/9 Brannmur"
sudo iptables -C INPUT -p tcp --dport 8080 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp --dport 8080 -j ACCEPT
sudo netfilter-persistent save

echo "== 8/9 Crontab"
CT=$(mktemp)
cat > "$CT" <<'CRON'
SHELL=/bin/bash
PATH=/home/user/venv/bin:/usr/local/bin:/usr/bin:/bin
*/2 * * * * cd /home/user/polyedge && ./restart_all.sh >> vm/restart.log 2>&1
@reboot sleep 40 && cd /home/user/polyedge && ./restart_all.sh >> vm/restart.log 2>&1
*/2 * * * * pgrep -f 'http.server 8080' >/dev/null || (cd /home/user/www && nohup python3 -m http.server 8080 >/dev/null 2>&1 &)
*/10 * * * * bash /home/user/polyedge/vm/refresh.sh >> /home/user/polyedge/vm/refresh.log 2>&1
*/5 * * * * bash /home/user/polyedge/vm/sync.sh >> /home/user/polyedge/vm/sync.log 2>&1
CRON
crontab "$CT"
rm -f "$CT"

echo "== 9/9 Starter"
export PATH=/home/user/venv/bin:$PATH
cd /home/user/polyedge && ./restart_all.sh
(cd /home/user/www && nohup python3 -m http.server 8080 >/dev/null 2>&1 &)
sleep 5
bash /home/user/polyedge/vm/refresh.sh || true
IP=$(curl -s --max-time 10 https://api.ipify.org || echo DIN-IP)
echo ""
echo "FERDIG. Testene kjører, og synkroniseres med GitHub ($REPO) hvert 5. minutt."
echo "Dashbord (oppdateres hvert 10. min): http://$IP:8080/$TOKEN/"
echo "Status:  http://$IP:8080/$TOKEN/status.txt"
echo "Ta vare på adressen. Den som har den, kan se dashbordet."
