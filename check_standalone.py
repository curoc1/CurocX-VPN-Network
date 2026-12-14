import json,sys,os,time,socket,subprocess
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError

def verify(exe):
    child=subprocess.Popen([exe,'serve'],stdout=subprocess.PIPE,env=dict(os.environ,STUDIO_PORT='0'))
    try:
        base=child.stdout.readline().decode().strip()
        assert base.startswith('http://127.0.0.1:')
        def read(path, status=200, **headers):
            req=Request(base+path,headers={'Sec-Fetch-Site':'same-origin','X-Studio':'read',**headers})
            try:
                with urlopen(req, timeout=6) as r:
                    assert r.status==status
                    return r.read()
            except HTTPError as e:
                if e.code!=status:raise
        def api(path):
            return json.loads(read('api/'+path))
        assert b'data-runtime="rust"' in read('')
        assert api('health')['engine']=='rust'
        read('api/inventory',403,**{'X-Studio':'no'})
        read('api/inventory',403,**{'Sec-Fetch-Site':'cross-site'})
        inv = json.loads(read('api/inventory',**{'X-Studio':'read'}))
        assert any(p['pid']==os.getpid() for p in inv['processes'])
        assert len(inv['services'])==12 and inv['adapters']
        read('api/sockets',403,**{'X-Studio':'no'})
        read('api/snapshot',403,Origin='https://invalid.invalid')
        read('api/measure/local',403,**{'Sec-Fetch-Site':'cross-site'})
        read('ip-city/index.json',404)
        read('api/provision',404)
        with socket.socket(type=socket.SOCK_DGRAM) as udp:
            udp.bind(('127.0.0.1',0))
            time.sleep(2.4)
            assert any(r['pid']==os.getpid() and r['local']['port']==udp.getsockname()[1] for r in api('sockets')['rows'])
            current=api('snapshot')
            assert current['engine']=='rust' and current['interfaces']
            assert len(api('history'))>=2
            assert isinstance(api('country/US'),list)
            assert 'controller' in api('client')
            assert api('measure/local')['ms'] is not None
            read('api/measure/local',429)
            print('PASS Rust Web API, live UDP, history, local ICMP, services, country, origin guards')
        if '--web' in sys.argv:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QTimer,QUrl,Qt
            from PySide6.QtWebEngineWidgets import QWebEngineView
            app=QApplication([])
            view=QWebEngineView()
            view.setAttribute(Qt.WA_DontShowOnScreen,True)
            view.resize(1380,860)
            view.show()
            view.load(QUrl(base))
            def check():
                view.page().runJavaScript("""Boolean(document.querySelector('.health')?.textContent.includes('Rust') && document.querySelector('.sky canvas') && document.querySelectorAll('nav button').length===6)""",lambda ok:app.exit(0 if ok else 1))
            QTimer.singleShot(13500,check)
            assert app.exec()==0
            print('PASS WebGL, Rust status and navigation')
    finally:
        child.terminate()
        child.wait(timeout=5)

if __name__=='__main__':
    verify(str(Path(sys.argv[1]).resolve()))
