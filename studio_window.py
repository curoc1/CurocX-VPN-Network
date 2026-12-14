"""Native Studio workspace. No web-to-command bridge or automatic driver startup."""
import importlib,sys,threading
from PySide6.QtCore import Qt,QUrl,QTimer
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,
    QPushButton,QStackedWidget,QLabel,QScrollArea,QMessageBox)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile

TOOLS={'pulse':'NetPulse','sockets':'SocketView','packet':'PacketScope','rates':'RateShield',
       'wifi':'AirSight','latency':'RoutePulse','api':'API Studio','tunnel':'TunnelGuard','shell':'CurocX Shell'}

def tool(key,testing=False):
    if key not in TOOLS: raise ValueError()
    m=importlib.import_module('studio_native.'+key+'.main')
    if key=='rates':
        core=m.NetLimiterCore(auto_start_shaper=False)
        core.start()
        try: view=m.RateShieldMainWindow(core)
        except Exception:
            core.stop()
            raise
    elif key=='latency':view=m.RoutePulseMainWindow(m.RoutePulseManager())
    elif key=='wifi':view=m.AirSightMainWindow(headless_screenshot=testing)
    elif key=='sockets':view=m.SocketViewMainWindow(screenshot_mode=testing)
    elif key=='packet':view=m.PacketScopeWindow()
    elif key=='tunnel':view=m.TunnelGuardWindow(m.WireGuardManager(),disable_timer=testing)
    elif key=='api':view=m.MainWindow(db_path=None)
    else:view=m.MainWindow()
    style=getattr(m,'DARK_QSS',None) or getattr(m,'DARK_STYLESHEET',None)
    if style:view.setStyleSheet(style)
    view.setWindowFlags(Qt.Widget)
    return view

class LocalPage(QWebEnginePage):
    def acceptNavigationRequest(self,url,kind,main):
        return main and url.scheme()=='http' and url.host()=='127.0.0.1' and url.port()==self.port

class Workspace(QMainWindow):
    def __init__(self,testing=False):
        super().__init__()
        self.setWindowTitle('CurocX Network Studio')
        self.resize(1500,930)
        self.testing=testing
        self.views={}
        self.buttons={}
        self.server=None
        root=QWidget()
        self.setCentralWidget(root)
        row=QHBoxLayout(root)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(0)
        rail=QWidget()
        rail.setObjectName('rail')
        rail.setFixedWidth(174)
        rail.setStyleSheet("""
        #rail{background:#090f1d;border-right:1px solid #222f46}
        #rail QLabel{font:600 11px 'Segoe UI';color:#90a4bf;padding:16px 9px 5px}
        #rail QPushButton{text-align:left;padding:11px 12px;font:14px 'Segoe UI';color:#c8d6ea;border:1px solid transparent;border-radius:8px}
        #rail QPushButton:hover{background:#182338}
        #rail QPushButton:checked{background:#123141;border-color:#1c505c;color:#68f2ed}
        """)
        row.addWidget(rail)
        left=QVBoxLayout(rail)
        left.setSpacing(3)
        self.stack=QStackedWidget()
        row.addWidget(self.stack,1)
        for key,label in dict(home='Genel bakış',**TOOLS).items():
            if key in ['home','pulse','wifi','api']:
                left.addWidget(QLabel({'home':'C U R O C X','pulse':'TRAFİK','wifi':'BAĞLANTI','api':'ARAÇLAR'}[key]))
            button=QPushButton(label)
            button.setCheckable(True)
            button.clicked.connect(lambda _,k=key:self.activate(k))
            self.buttons[key]=button
            left.addWidget(button)
        left.addStretch()
        close=QPushButton('Modülü kapat')
        close.clicked.connect(self.release)
        left.addWidget(close)
        self.key='home'
        web=QWidget() if testing else self.dashboard()
        self.stack.addWidget(web)
        self.views['home']=web
        self.activate('home')

    def dashboard(self):
        from pathlib import Path
        libs=str(Path(__file__).resolve().parent/'.runtime.local')
        if libs not in sys.path:sys.path.insert(0,libs)
        import studio
        self.server=studio.StudioServer((studio.HOST,0),studio.Local)
        studio.PORT=self.server.server_port
        threading.Thread(target=studio.monitor,daemon=True).start()
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        web=QWebEngineView()
        profile=QWebEngineProfile.defaultProfile()
        page=LocalPage(profile,web)
        page.port=studio.PORT
        web.setPage(page)
        web.load(QUrl(f'http://127.0.0.1:{studio.PORT}/'))
        return web

    def activate(self,key):
        if key not in self.views:
            try: view=tool(key,self.testing)
            except Exception as exc:
                self.buttons[key].setChecked(False)
                if self.testing:raise
                QMessageBox.warning(self,TOOLS[key],f'Modül açılamadı ({type(exc).__name__}). Bağımlılıkları kontrol edin.')
                return
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(view)
            self.stack.addWidget(scroll)
            self.views[key]=scroll
        self.stack.setCurrentWidget(self.views[key])
        self.setWindowTitle('CurocX Network Studio · '+TOOLS.get(key,'Genel bakış'))
        self.key=key
        for k,b in self.buttons.items():b.setChecked(k==key)

    def release(self):
        if self.key=='home':return
        box=self.views[self.key]
        if box.widget().close():
            del self.views[self.key]
            self.stack.removeWidget(box)
            box.deleteLater()
            self.activate('home')

    def closeEvent(self,event):
        for k in list(self.views):
            if k!='home':
                self.activate(k)
                self.release()
                if k in self.views:
                    event.ignore()
                    return
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        super().closeEvent(event)

if __name__=='__main__':
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    w=Workspace('--verify' in sys.argv)
    if w.testing:
        for key in TOOLS:
            print(key,flush=True)
            w.activate(key)
            app.processEvents()
            assert w.stack.currentWidget().widget().centralWidget() is not None
            w.release()
            app.processEvents()
            assert key not in w.views
        print('native PASS')
        w.close()
    else:
        w.showMaximized()
        sys.exit(app.exec())
