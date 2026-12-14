"""Install the prebuilt Windows components and the bundled local datasets."""
from pathlib import Path
import hashlib
import shutil
import zipfile
from restore_assets import restore

root = Path(__file__).resolve().parent
runtime = root / "runtime.zip"
if hashlib.sha256(runtime.read_bytes()).hexdigest() != "1f747b9dd542153967212e400a1b6e30a378c886f473a15edb2f5eca9376b25f":
    raise ValueError("Invalid runtime.zip. Extract the complete Windows package again.")
restore()
shutil.copytree(root / "public", root / "dist-global", dirs_exist_ok=True)
with zipfile.ZipFile(runtime) as package:
    package.extractall(root)
print("Windows v1.0.0 ready")
