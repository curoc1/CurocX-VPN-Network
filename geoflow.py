"""Resolve public destinations in memory using Astra's local DB-IP index."""
from bisect import bisect_right
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
import gzip, json, struct

ROOT = Path(__file__).parent / "ip-city"

@lru_cache(maxsize=1)
def index():
    return {int(w): [int(k,16) for k in keys]
            for w,keys in json.loads((ROOT/"index.json").read_text()).items()}

@lru_cache(maxsize=32)
def block(w, n):
    with gzip.open(ROOT / f"{w}-{n}.gz") as stream:
        return stream.read()

@lru_cache(maxsize=2048)
def destination(address):
    ip = ip_address(address)
    ip = getattr(ip,"ipv4_mapped",None) or ip
    if not ip.is_global or ip.is_multicast:
        return None
    key = ip.packed
    w = len(key)
    n = bisect_right(index()[w], int(ip))-1
    if n < 0:
        return None
    data = block(w,n)
    size = 2*w+6
    lo, hi = 0, len(data)//size
    while lo < hi:
        mid = (lo+hi)//2
        start = mid*size+w
        if data[start:start+w] < key:
            lo = mid+1
        else:
            hi = mid
    off = lo*size
    if off+size > len(data) or data[off:off+w] > key:
        return None
    lat,lon,code = struct.unpack_from(">hh2s",data,off+2*w)
    return lat/10,lon/10,code.decode("ascii")

def summarize(counts):
    return [dict(point=dict(lat=y,lon=x),code=code,count=count)
            for (y,x,code),count in counts.most_common(100)]
