"""Read-only socket inventory for the local Studio page."""
import json
import socket
import threading
import time
from collections import Counter

import psutil

_lock = threading.Lock()
_last_sample = None
_last_sample_at = float("-inf")


def _sample():
    at = time.time_ns() // 1_000_000
    try:
        connections = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        return {"at": at, "rows": None, "error": "İşletim sistemi soket listesini okumaya izin vermedi."}
    except (OSError, psutil.Error):
        return {"at": at, "rows": None, "error": "Soket listesi okunamadı."}

    names = {}
    try:
        for process in psutil.process_iter(("pid", "name")):
            names[process.info["pid"]] = process.info["name"]
    except (OSError, psutil.Error):
        pass

    rows = []
    occurrences = Counter()
    for connection in connections:
        family = {socket.AF_INET: 4, socket.AF_INET6: 6}.get(connection.family)
        protocol = {socket.SOCK_STREAM: "TCP", socket.SOCK_DGRAM: "UDP"}.get(connection.type)
        if family is None or protocol is None or not connection.laddr:
            continue
        local_ip, local_port = connection.laddr[:2]
        remote = dict(zip(("ip", "port"), connection.raddr[:2])) if connection.raddr else None
        pid = connection.pid
        # TCP state can change without opening a different socket.
        identity = (family, protocol, pid, local_ip, local_port, connection.raddr[:2], connection.fd)
        occurrences[identity] += 1
        rows.append({
            "id": json.dumps((*identity, occurrences[identity]), separators=(",", ":")),
            "process": names.get(pid) or (f"PID {pid}" if pid is not None else "Bilinmiyor"),
            "pid": pid,
            "protocol": protocol,
            "family": family,
            "local": {"ip": local_ip, "port": local_port},
            "remote": remote,
            "state": connection.status if protocol == "TCP" else "",
        })
    return {"at": at, "rows": rows}


def snapshot() -> dict:
    """Return one sample of the sockets visible to Studio's operating-system account."""
    global _last_sample, _last_sample_at
    with _lock:
        if time.monotonic() - _last_sample_at >= 0.8:
            _last_sample = _sample()
            _last_sample_at = time.monotonic()
        return _last_sample
