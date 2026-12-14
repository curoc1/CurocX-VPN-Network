"""Install the prebuilt Windows components and the bundled local datasets."""
from pathlib import Path
import hashlib
import shutil
import zipfile
from restore_assets import restore

root = Path(__file__).resolve().parent
runtime = root / "runtime.zip"
if hashlib.sha256(runtime.read_bytes()).hexdigest() != "28188e1013c58c63249025a97bcb8d9816a5c1ea53369fade6b98387ab06879b":
    raise ValueError("Invalid runtime.zip. Extract the complete Windows package again.")
restore()
shutil.copytree(root / "public", root / "dist-global", dirs_exist_ok=True)
with zipfile.ZipFile(runtime) as package:
    package.extractall(root)
print("Windows v1.1.0 ready")
