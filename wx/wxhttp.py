import json, time, gzip, urllib.request
def get(u, tries=6):
    for a in range(tries):
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={'Accept-Encoding': 'gzip', 'User-Agent': 'research-client'}), timeout=90)
            b = r.read(); return json.loads(gzip.decompress(b) if r.headers.get('Content-Encoding') == 'gzip' else b)
        except Exception as e:
            last = e; time.sleep(2 * (a + 1))
    raise RuntimeError(f'{u}: {last}')
