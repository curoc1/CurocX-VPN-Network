"""Build the Windows installer from the exact published Windows Git tree."""
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import zipfile

root = pathlib.Path(__file__).resolve().parents[1]
commit = "a1197af645014536dcbd72b9c89fa616033d198a"
version = "1.3.5"
out = root / f"CurocX-Network-Setup-{version}-x64.exe"

with tempfile.TemporaryDirectory(dir=root, suffix=".local") as tmp:
    stage = pathlib.Path(tmp)
    archive = stage / "release.zip"
    subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), commit], cwd=root, check=True)
    files, dirs = [], set()
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            file = pathlib.Path(entry.filename)
            if entry.is_dir() or file.parts[0] in {"src", "rust", "site", "docs"}:
                continue
            if len(file.parts) == 1 and (file.suffix not in {".cmd", ".py", ".sh", ".zip", ".lock", ".txt"} or
                    file.name.startswith(("test_", "check_", "build_", "Setup-Windows", "Cargo"))):
                continue
            if file.is_absolute() or ".." in file.parts or "$" in str(file):
                raise ValueError(file)
            z.extract(entry, stage / "payload")
            files.append(file)
            dirs.update(d for d in file.parents if d.parts)
    import windows
    import shutil
    subprocess.run(["cargo", "build", "--release", "--locked"], cwd=root, check=True)
    shutil.copyfile(root / "target/release/curocx-network.exe", stage / "payload/bin/curocx-network.exe")
    shutil.copyfile(root / "dashboard.zip", stage / "payload/dashboard.zip")
    shutil.copytree(root / "public/brand", stage / "payload/public/brand", dirs_exist_ok=True)
    shutil.copyfile(root / "public/curox-word.svg", stage / "payload/public/curox-word.svg")
    windows.host(root, stage)
    files.extend(f.relative_to(stage / "payload") for f in (stage / "payload").iterdir()
                 if f.is_file() and f.relative_to(stage / "payload") not in files)
    deletes = [f'Delete "$INSTDIR\\{file}"' for file in files]
    deletes += [f'RMDir "$INSTDIR\\{d}"' for d in sorted(dirs, key=lambda d: (-len(d.parts), str(d)))]
    (stage / "remove.nsh").write_text("\n".join(deletes), encoding="utf-8-sig")
    (stage / "setup.nsi").write_text((root / "installer/setup.nsi").read_text(encoding="utf-8"), encoding="utf-8-sig")
    subprocess.run([sys.argv[1], "/V2", f"/DVERSION={version}", "setup.nsi"], cwd=stage, check=True)
    windows.setup(root, stage, out)
print(out.name, out.stat().st_size, hashlib.sha256(out.read_bytes()).hexdigest())
