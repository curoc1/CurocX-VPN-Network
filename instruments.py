"""Read-only local diagnostics with fixed ICMP targets and no arbitrary command input."""
import socket,threading,time
_lock=threading.Lock()
_next={}

def measure(name):
    with _lock:
        now=time.monotonic()
        if now<_next.get(name,0): raise TimeoutError()
        _next[name]=now+(5 if name=='wifi' else .75)
    if name=='wifi':
        from studio_native.wifi.core import WindowsWifiScanner,compute_channel_recommendations
        result=WindowsWifiScanner().scan(trigger_scan=False)
        fields=('ssid','band','channel','channel_width_mhz','rssi_dbm','security','connected')
        rows=[{k:getattr(ap,k) for k in fields} for ap in sorted(result.aps,key=lambda a:-a.rssi_dbm)]
        hints={k:[i['channel'] for i in v['recommended']] for k,v in compute_channel_recommendations(result.aps).items() if v['ap_count']}
        return dict(rows=rows,hints=hints,backend=result.scanner_backend,unavailable=bool(result.error))
    from studio_native.latency.core import WindowsIcmpEngine
    address={'local':'127.0.0.1','astra':'test.curocx.com'}[name]
    dest=socket.gethostbyname(address)
    engine=WindowsIcmpEngine(max_workers=1)
    try:
        sample=engine.ping_once(dest,timeout_ms=1500)
        return {'ms':sample.rtt_ms if sample.reached and not sample.lost else None}
    finally:engine.close()
