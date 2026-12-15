"""Build the native Windows host and single-screen installer using Framework 4.8."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import urllib.request
import xml.etree.ElementTree as ET

framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
sdk = Path.home() / ".nuget/packages/microsoft.web.webview2/1.0.3179.45"


def compile_app(root, stage, source, output, extra):
    refs = ["System", "System.Core", "System.Xaml", "WPF/WindowsBase",
            "WPF/PresentationCore", "WPF/PresentationFramework"]
    subprocess.run([framework / "csc.exe", "/nologo", "/target:winexe", "/platform:x64",
                    "/optimize+", "/codepage:65001", "/win32icon:app.ico", "/out:" + str(output),
                    *["/r:" + str(framework / (r + ".dll")) for r in refs],
                    *extra, root / "installer" / source], cwd=stage, check=True)


def host(root, stage):
    png = root / "icon.local.png"
    if not png.exists():
        urllib.request.urlretrieve("https://www.curocx.com/curox-alpha-64.png", png)
    data = png.read_bytes()
    assert hashlib.sha256(data).hexdigest() == "21741998cd6c5a3023df1f446926ab7d9cfb277661a9133e45b7f3e45b597fb2"
    w, h = struct.unpack(">II", data[16:24])
    (stage / "app.ico").write_bytes(struct.pack("<HHHBBBBHHII", 0,1,1,w,h,0,0,1,32,len(data),22)+data)
    dest = stage / "payload"
    refs = []
    for part in ["Core", "Wpf"]:
        dll = sdk / "lib/net462" / ("Microsoft.Web.WebView2." + part + ".dll")
        shutil.copyfile(dll, dest / dll.name)
        refs.append("/r:" + str(dll))
    shutil.copyfile(sdk / "runtimes/win-x64/native/WebView2Loader.dll", dest / "WebView2Loader.dll")
    for doc in ["LICENSE.txt", "NOTICE.txt"]:
        shutil.copyfile(sdk / doc, dest / ("WebView2-" + doc))
    compile_app(root, stage, "Desktop.cs", dest / "CurocX Network.exe", refs)


def setup(root, stage, out):
    paths = [e.get("d") for e in ET.parse(root / "public/brand/ember.svg").iter() if e.get("d")]
    logo = '<Canvas><Canvas.RenderTransform><ScaleTransform ScaleX=".831"/></Canvas.RenderTransform>'
    logo += ''.join(f'<Path Data="{d}" Stroke="#FF7900" StrokeThickness="4"/>' for d in paths[:3])
    logo += ''.join(f'<Ellipse Canvas.Left="{340-r}" Canvas.Top="{51-r}" Width="{2*r}" Height="{2*r}" Stroke="#FF7900" StrokeThickness="4"/>' for r in [47,39,31])
    logo += f'<Path Canvas.Left="395" Data="{paths[3]}" Stroke="#FF7900" StrokeThickness="4"/></Canvas>'
    logo += f'<Path Canvas.Left="84" Data="{paths[4]}" Fill="White"/><Path Canvas.Left="84" Data="{paths[5]}" Stroke="White" StrokeThickness="2"/>'
    xaml = (root / "installer/Setup.xaml").read_text(encoding="utf-8").replace("LOGO", logo)
    (stage / "View.xaml").write_text(xaml, encoding="utf-8")
    payload = stage / "payload"
    manifest = "\n".join(hashlib.sha256(f.read_bytes()).hexdigest() + " " + str(f.relative_to(payload))
                          for f in sorted(payload.rglob("*")) if f.is_file())
    (stage / "checksums").write_text(manifest, encoding="utf-8")
    compile_app(root, stage, "Setup.cs", out, ["/resource:View.xaml,View", "/resource:checksums,Checksums",
        "/resource:CurocX-Network-Setup.exe,Package",
        "/resource:" + str(root / "site/CurocxNetwork/overview.png") + ",Earth"])
