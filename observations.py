"""Read-only public exit estimate and orbital data. Never forward a connection list."""
import gzip
from pathlib import Path
from http.client import HTTPException
import json
import threading
import time
from ipaddress import ip_address
from urllib.request import build_opener, HTTPRedirectHandler, Request
from geoflow import destination

class FixedHost(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def read(url, limit, timeout):
    request = Request(url, headers={'Accept-Encoding':'gzip', 'Cache-Control':'no-cache'})
    with build_opener(FixedHost).open(request, timeout=timeout) as response:
        stream=gzip.GzipFile(fileobj=response) if response.headers.get('Content-Encoding')=='gzip' else response
        raw=stream.read(limit+1)
        if len(raw)>limit: raise ValueError()
        data=json.loads(raw)
        if not isinstance(data,dict): raise ValueError()
        return data

def exit_location():
    # Only query self endpoints. Do not send an IP parameter, even for the fallback.
    for source,url in [('IPWho.is','https://ipwho.is/?fields=success,ip,latitude,longitude,city,country'),
                       ('ipify','https://api.ipify.org?format=json')]:
        try:
            row=read(url,16000,5)
            if row.get('success') is False: continue
            ip=ip_address(str(row['ip']))
            if not ip.is_global or ip.is_multicast: continue
            lat,lon=row.get('latitude'),row.get('longitude')
            if source=='IPWho.is' and type(lat) in (float,int) and type(lon) in (float,int) and -90<=lat<=90 and -180<=lon<=180:
                label=', '.join(v[:70] for v in (row.get('city'),row.get('country')) if isinstance(v,str) and v)
            else:
                point=destination(str(ip))
                if not point: continue
                lat,lon,label=point
                source+=' + DB-IP'
            return dict(lat=round(lat,3),lon=round(lon,3),label=label,source=source)
        except (ValueError,OSError,KeyError,TypeError,HTTPException):
            continue
    raise ValueError()

def satellites():
    value=read('https://test.curocx.com/api/live/satellites',4300000,12)
    if not isinstance(value.get('tle'),str) or not value['tle'].strip(): raise ValueError()
    current={k:value.get(k) for k in ('tle','source','retrievedAt','count','stale_tle')}
    cache=Path(__file__).with_name('orbits.local')
    try:
        if len(current['tle'])>1800000 and current.get('stale_tle') is False and current['tle'].count('\n1 ')>10000:
            tmp=cache.with_suffix('.tmp.local')
            tmp.write_text(json.dumps(current),encoding='utf8')
            tmp.replace(cache)
        elif cache.is_file() and cache.stat().st_size<4300000:
            current['baseline']=json.loads(cache.read_text(encoding='utf8'))
    except (ValueError,OSError):pass
    return current

class Cached:
    def __init__(self,load,ttl):
        self.lock=threading.Lock()
        self.value=None
        self.expires=0
        self.load,self.ttl=load,ttl

    def get(self):
        with self.lock:
            if time.monotonic()>=self.expires:
                self.value=None
                self.expires=time.monotonic()+30
                try:
                    self.value=json.dumps(self.load(),ensure_ascii=False,allow_nan=False).encode()
                except (HTTPException,EOFError) as error:
                    raise ValueError() from error
                self.expires=time.monotonic()+self.ttl
            if self.value is None: raise ValueError()
            return self.value

sources={'/api/origin':Cached(exit_location,60),'/api/live/satellites':Cached(satellites,3600)}
