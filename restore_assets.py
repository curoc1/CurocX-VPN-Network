"""Restore v1 data from local, checksummed ZIP volumes without downloading anything."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'assets'
ALLOWED = {
    'geo': ('ip-city/',),
    'globe': ('public/surfaces/', 'public/terrain/'),
    'orbit': ('public/models/', 'public/data/active-gp.json'),
}

def restore():
    manifest = json.loads((BASE / 'manifest.json').read_text(encoding='utf-8'))
    for key, prefixes in ALLOWED.items():
        spec = manifest[key]
        parts = spec['parts']
        if parts != [f'{key}.{i:02d}.pack' for i in range(len(parts))]:
            raise ValueError('Invalid data manifest')
        payload = b''.join((BASE / name).read_bytes() for name in parts)
        if hashlib.sha256(payload).hexdigest() != spec['sha256']:
            raise ValueError(f'Corrupt {key} pack. Extract the complete release again.')
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 120_000_000:
                raise ValueError('Unexpected archive size')
            for item in archive.infolist():
                path = (ROOT / item.filename).resolve()
                if (not path.is_relative_to(ROOT) or not path.relative_to(ROOT).as_posix().startswith(prefixes)
                    or path.suffix not in {'.json', '.gz', '.glb', '.webp'}):
                    raise ValueError('Invalid data path')
                content = archive.read(item)
                if not path.exists() or path.read_bytes() != content:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
            print(f'{key}: {len(archive.filelist)} files verified')

if __name__ == '__main__':
    restore()
