#!/usr/bin/env python3
"""Build a portable, unpaired release with distinct Mac server and Kindle client directories."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_public import export
from scan_public import scan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    parser.add_argument('--go', help='Go 1.23.x compiler for the legacy Kindle kernel')
    args = parser.parse_args()
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    version = (ROOT / 'VERSION').read_text().strip()
    with tempfile.TemporaryDirectory(prefix='ai-ink-release-') as temporary:
        package = Path(temporary) / ('ai-ink-dashboard-' + version)
        export(ROOT, package)
        client = package / 'kindle-client'
        command = [sys.executable, str(ROOT / 'prepare_native.py'), '--public', '--output', str(client)]
        if args.go:
            command += ['--go', args.go]
        subprocess.run(command, check=True)
        documents = client / 'documents'; documents.mkdir()
        for name in ('codex-start-dashboard.sh', 'codex-stop-dashboard.sh'):
            (client / name).replace(documents / name)
        if not scan(package)['ok']:
            raise SystemExit('Release privacy scan failed')
        files = {str(path.relative_to(package)): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(package.rglob('*')) if path.is_file()}
        (package / 'MANIFEST.json').write_text(json.dumps({'product': 'ai-ink-dashboard', 'version': version,
                                                         'files': files}, indent=2) + '\n')
        archive = output / ('ai-ink-dashboard-' + version + '-macos.zip')
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as stream:
            for path in sorted(package.rglob('*')):
                if path.is_file():
                    entry = zipfile.ZipInfo(str(path.relative_to(package.parent)), date_time=(1980, 1, 1, 0, 0, 0))
                    entry.create_system = 3
                    entry.external_attr = (0o100000 | (path.stat().st_mode & 0o777)) << 16
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    stream.writestr(entry, path.read_bytes())
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        (output / (archive.name + '.sha256')).write_text(checksum + '  ' + archive.name + '\n')
        print(json.dumps({'archive': str(archive), 'sha256': checksum, 'files': len(files), 'paired': False}))


if __name__ == '__main__':
    main()
