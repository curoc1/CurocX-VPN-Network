"""Loopback monitoring with explicit SSH provisioning."""
from provision import handle
from desktop import client
from observations import sources
from geoflow import destination, summarize
import os, re, gzip
import collections, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import mimetypes, psutil
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parent / "dist-global"
HOST = "127.0.0.1"
PORT = int(os.getenv("STUDIO_PORT", "4390"))
sample = None
country_details = None
history = collections.deque(maxlen=900)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def observations(kind, query):
    args = parse_qs(query, max_num_fields=4)
    lat, lon = (float(args[k][0]) for k in ("lat","lon"))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError()
    opts = {"lat":round(lat,2), "lon":round(lon,2)}
    opts.update({"radius":250} if kind == "aircraft" else {"span":10})
    url = "https://test.curocx.com/api/live/" + kind + "?" + urlencode(opts)
    with build_opener(NoRedirect).open(url,timeout=14) as response:
        value = json.loads(response.read(8_000_001))
    if not isinstance(value,dict) or not isinstance(value.get("data"),list):
        raise ValueError()
    return json.dumps(value, allow_nan=False).encode()

def counters():
    return {n: (s.bytes_recv,s.bytes_sent) for n,s in psutil.net_io_counters(pernic=True).items()}

def monitor():
    global sample, country_details
    prev = counters()
    last = time.monotonic()
    while True:
        time.sleep(1)
        now = time.monotonic()
        latest = counters()
        up = psutil.net_if_stats()
        rows = []
        for n,v in latest.items():
            if n in up and up[n].isup and not n.lower().startswith('loopback'):
                rows.append(dict(name=n, rates=[max(0,round((x-y)/(now-last))) for x,y in zip(v,prev.get(n,v))]))
        prev,last = latest,now
        apps = collections.Counter()
        targets = collections.Counter()
        details = collections.defaultdict(collections.Counter)
        try:
            names = {p.info["pid"]:p.info["name"] for p in psutil.process_iter(["pid","name"])}
            for c in psutil.net_connections(kind="tcp"):
                if c.status == "ESTABLISHED" and c.raddr and c.raddr.ip not in ("127.0.0.1","::1"):
                    apps[names.get(c.pid) or "Bilinmiyor"] += 1
                    try:
                        point = destination(c.raddr.ip)
                        if point:
                            targets[point] += 1
                            details[point[2]][(c.raddr.ip,names.get(c.pid) or "Bilinmiyor",c.raddr.port)] += 1
                    except (ValueError, KeyError, OSError):
                        pass
            processes = apps.most_common()
        except (psutil.Error,OSError):
            processes = None
        country_details = details if processes is not None else None
        sample = dict(at=int(time.time()*1000), interfaces=rows, apps=processes, targets=summarize(targets) if processes is not None else None)
        history.append(dict(at=sample["at"], interfaces=rows, apps=None))

class StudioServer(ThreadingHTTPServer):
    request_queue_size = 128

class Local(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def handle(self):
        try:
            super().handle()
        except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
            # Browser navigated away or cancelled an outstanding feed request.
            self.close_connection=True

    def log_message(self,*args): pass
    def do_POST(self):
        local=f"http://{HOST}:{PORT}"
        if (self.path!='/api/provision' or self.headers.get("Host")!=f"{HOST}:{PORT}"
            or self.headers.get("Origin")!=local or self.headers.get("Sec-Fetch-Site")!="same-origin"
            or self.headers.get("Content-Type")!="application/json" or self.headers.get("X-Studio")!="setup"
            or self.headers.get("Transfer-Encoding")):
            return self.send_error(403)
        status=200
        try:
            self.connection.settimeout(10)
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=2048: return self.send_error(413)
            value=handle(json.loads(self.rfile.read(size)))
        except (json.JSONDecodeError,UnicodeDecodeError):
            return self.send_error(400)
        except ValueError as exc:
            value=dict(message=str(exc)); status=400
        except Exception:
            value=dict(message="İşlem tamamlanamadı. Sunucu ve profil klasörünü kontrol et."); status=500
        body=json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        origin = "http://"+str(self.headers.get("Host"))
        if origin != f"http://{HOST}:{PORT}" or self.headers.get("Origin",origin)!=origin or self.headers.get("Sec-Fetch-Site","none") not in ("same-origin","none"):
            return self.send_error(403)
        route = self.path.split('?')[0]
        observed = None
        if route in ('/api/sockets','/api/measure/local','/api/measure/astra','/api/measure/wifi'):
            if self.headers.get("Sec-Fetch-Site")!="same-origin" or self.headers.get("X-Studio")!="read":
                return self.send_error(403)
            try:
                from sockets_view import snapshot as sockets
                from instruments import measure
                val=sockets() if route=='/api/sockets' else measure(route.rsplit('/',1)[1])
                data=json.dumps(val,allow_nan=False).encode()
            except TimeoutError:
                return self.send_error(429)
            except Exception:
                return self.send_error(503)
            mime='application/json'
        elif route in sources:
            if self.headers.get("Sec-Fetch-Site")!="same-origin":
                return self.send_error(403)
            try:
                data=sources[route].get()
            except (ValueError, OSError, TypeError):
                return self.send_error(503)
            mime='application/json'
        elif route == '/api/live/world-aircraft' or re.fullmatch(r'/api/tiles/1/[01]/[01]',route):
            planes = route.endswith('aircraft')
            url = ('https://test.curocx.com/api/live/world-aircraft' if planes else
                   'https://ais.openwaters.io/v1/vessels/tiles/'+route[-5:]+'?kind=vessel&max_age=5m&max_age_moving=5m')
            try:
                req=Request(url,headers={'Accept-Encoding':'gzip','Cache-Control':'no-cache'})
                with build_opener(NoRedirect).open(req, timeout=28) as response:
                    reader=gzip.GzipFile(fileobj=response) if response.headers.get('Content-Encoding')=='gzip' else response
                    data=reader.read(8000001)
                    if len(data)>8000000: raise ValueError()
                    if not planes: observed=response.headers.get('Date')
                mime='application/json' if planes else 'application/octet-stream'
            except (OSError,ValueError):
                return self.send_error(502)
        elif route in ('/api/live/aircraft','/api/live/vessels'):
            try:
                data=observations(route.split('/')[-1],self.path.partition('?')[2])
            except (ValueError,KeyError):
                return self.send_error(400)
            except (OSError,TimeoutError):
                return self.send_error(502)
            mime='application/json'
        elif re.fullmatch('/api/country/[A-Z]{2}',route):
            snapshot=country_details
            if snapshot is None: return self.send_error(503)
            rows=snapshot.get(route[-2:],collections.Counter())
            data=json.dumps([dict(ip=ip,app=app,port=port,count=count,point=destination(ip)[:2] if destination(ip) else None)
                             for (ip,app,port),count in rows.most_common()]).encode()
            mime='application/json'
        elif route == '/api/client':
            if self.headers.get("Sec-Fetch-Site")!="same-origin":
                return self.send_error(403)
            data=json.dumps(client()).encode()
            mime='application/json'
        elif route == '/api/history':
            data=json.dumps(list(history)).encode()
            mime='application/json'
        elif route in ('/api/health','/api/snapshot'):
            body = {"service":"Network Studio","mode":"local"} if route.endswith("health") else sample
            if not body: return self.send_error(503)
            data = json.dumps(body).encode()
            mime = 'application/json'
        else:
            p=(ROOT/('index.html' if route=='/' else route.lstrip('/'))).resolve()
            if not p.is_relative_to(ROOT) or not p.is_file(): return self.send_error(404)
            data=p.read_bytes()
            mime='text/javascript' if p.suffix=='.js' else mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
        self.send_response(200)
        if observed and re.fullmatch("[a-zA-Z0-9 ,:]+", observed): self.send_header("X-Observed-Date",observed)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'self' blob: https: http:")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        try: self.wfile.write(data)
        except ConnectionError: pass

if __name__ == "__main__":
    server=StudioServer((HOST,PORT),Local)
    threading.Thread(target=monitor,daemon=True).start()
    print(f"http://{HOST}:{PORT}",flush=True)
    server.serve_forever()

