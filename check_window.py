import sys
from studio_window import QApplication,Workspace,QTimer,Qt
app=QApplication([])
w=Workspace()
w.setAttribute(Qt.WA_DontShowOnScreen,True)
w.show()
def result(ok):
    print('Studio web + WebGL',ok,flush=True)
    if ok:
        w.activate('api')
        w.activate('packet')
        assert w.views['api'].widget().centralWidget() is not None
        w.activate('home')
    w.close()
    app.exit(0 if ok else 1)
def check():
    w.views['home'].page().runJavaScript("!!document.querySelector('.top nav') && !!document.querySelector('.sky canvas') && document.querySelectorAll('nav button').length===6",result)
QTimer.singleShot(13000,check)
sys.exit(app.exec())
