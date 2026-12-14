"""Read-only local desktop integration. No profile contents or peer identifiers leave this module."""
import os, subprocess, time
from pathlib import Path
import psutil

TUNNEL='CurocXLinuxTunnel'

def service(name):
    try:
        return psutil.win_service_get(name).status()
    except psutil.NoSuchProcess:
        return 'missing'
    except (AttributeError, OSError, psutil.Error):
        return 'unknown'

def client():
    status=service('WireGuardTunnel$'+TUNNEL)
    up=bool(getattr(psutil.net_if_stats().get(TUNNEL),'isup',False))
    age=None
    if up and status=='running' and os.name=='nt':
        wg=Path(os.environ['ProgramFiles'])/'WireGuard'/'wg.exe'
        try:
            result=subprocess.run([str(wg),'show',TUNNEL,'latest-handshakes'],
                creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True,timeout=2,check=True)
            stamp=max(int(line.split()[-1]) for line in result.stdout.splitlines())
            if 0<stamp<=time.time(): age=int(time.time()-stamp)
        except (OSError,ValueError,IndexError,subprocess.SubprocessError):
            pass
    return dict(tunnel=status,adapter=up,handshake=age,controller=service('CurocXVpnService'),
                observer=service('CurocXFlowObserver'))
