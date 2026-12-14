"""Prepare the desktop UI from the same web build used by the Rust edition."""
from pathlib import Path
from zipfile import ZipFile
from shutil import copytree
import os
from restore_assets import restore


def prepare():
    os.chdir(Path(__file__).resolve().parent)
    restore()
    dest = Path('dist-global')
    copytree("public", dest, dirs_exist_ok=True)
    with ZipFile("dashboard.zip") as bundle:
        for name in bundle.namelist():
            file = (dest / name).resolve()
            if not file.is_relative_to(dest.resolve()):
                raise ValueError("Invalid UI path")
            data = bundle.read(name)
            if name == 'index.html':
                data = data.replace(b' data-runtime="rust"', b' data-runtime="desktop"')
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)


if __name__ == '__main__':
    prepare()
