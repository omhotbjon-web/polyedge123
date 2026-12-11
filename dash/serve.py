#!/usr/bin/env python3
"""Local dashboard server: rebuilds dash/index.html every 5 min (and syncs the real wallet if configured),
serves it at http://127.0.0.1:8765 . Run on your own machine after restore:  python3 dash/serve.py
"""
import http.server, functools, os, subprocess, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get('DASH_PORT', 8765))


def loop():
    while True:
        for cmd in (['real/sync.py'], ['dash/build.py']):
            subprocess.run([sys.executable] + cmd, cwd=ROOT)
        time.sleep(300)


threading.Thread(target=loop, daemon=True).start()
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.path.join(ROOT, 'dash'))
print(f'dashboard: http://127.0.0.1:{PORT}/')
http.server.ThreadingHTTPServer(('127.0.0.1', PORT), handler).serve_forever()
