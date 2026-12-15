"""Build the standalone web client archive after npm run build."""
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import subprocess

root = Path("dist-global")
paths = ["index.html", *sorted("assets/"+p.name for p in (root/"assets").glob("*") if p.suffix in (".js", ".css"))]
paths.extend(p.removeprefix("public/") for p in subprocess.check_output(["git","ls-files","public/"],text=True).splitlines())
with ZipFile("dashboard.zip","w") as archive:
    for name in paths:
        if name == 'curox-ignition.webp':
            continue
        body = (root/name).read_bytes()
        if name == "index.html":
            body = body.replace(b'<html lang="tr"', b'<html data-runtime="rust" lang="tr"')
        archive.writestr(ZipInfo(name),body,compress_type=ZIP_DEFLATED,compresslevel=9)
