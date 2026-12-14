"""Run Studio with optional project-local dependencies."""
from pathlib import Path
import runpy
import sys

if __name__ == '__main__':
    root=Path(__file__).resolve().parent
    if (root/'.runtime.local').is_dir():
        sys.path.insert(0,str(root/'.runtime.local'))
    runpy.run_path(str(root/'studio.py'),run_name='__main__')
