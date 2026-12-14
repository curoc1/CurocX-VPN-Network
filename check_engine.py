import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen

def verify(engine):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    def get(path):
        req = Request(url + "/api/" + path, headers={"Sec-Fetch-Site":"same-origin", "X-Studio":"read"})
        with urlopen(req, timeout=3) as result:
            return json.load(result)
    with socket.socket(type=socket.SOCK_DGRAM) as udp:
        udp.bind(("127.0.0.1",0))
        env = dict(os.environ, STUDIO_PORT=str(port), STUDIO_ENGINE=engine)
        proc = subprocess.Popen([sys.executable,"-B","studio.py"], env=env)
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    raise RuntimeError("Studio exited")
                try:
                    if get("health")["engine"] == engine:
                        break
                except OSError:
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError("Requested engine did not start")
            first = get("snapshot")
            time.sleep(2.2)
            latest = get("snapshot")
            assert latest["at"] > first["at"] and latest["engine"] == engine
            assert len(get("history")) >= 2
            assert all(len(i["rates"]) == 2 and min(i["rates"]) >= 0 for i in latest["interfaces"])
            rows = get("sockets")["rows"]
            assert any(r["pid"] == os.getpid() and r["protocol"] == "UDP" and
                       r["local"]["port"] == udp.getsockname()[1] for r in rows)
            for target in latest["targets"][:3]:
                assert isinstance(get("country/" + target["code"]), list)
            print(engine, "OK", len(latest["interfaces"]), "interfaces,", len(rows), "sockets,", len(latest["targets"]), "locations")
        finally:
            proc.terminate()
            proc.wait(timeout=5)

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    verify("rust")
    verify("python")
