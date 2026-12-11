export PATH=/home/user/venv/bin:$PATH
TOKEN=$(cat /home/user/www/.token)
cd /home/user/polyedge && python3 dash/build.py && cp dash/index.html /home/user/www/$TOKEN/index.html
bash /home/user/polyedge/vm/status.sh > /home/user/www/$TOKEN/status.txt 2>&1
