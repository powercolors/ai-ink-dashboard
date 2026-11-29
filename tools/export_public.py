#!/usr/bin/env python3
"""Export an allowlisted source tree, never the developer working tree or its history."""
import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_public import scan

ROOT_FILES = ('ai_ink.py', 'deployment.py', 'prepare_native.py', 'VERSION', 'config.example.json',
              'README.md', 'LICENSE', '.gitignore', 'SECURITY.md', 'SUPPORT.md')
SERVER_FILES = ('server.py', 'app_config.py', 'task_status.py', 'task_activity.py', 'zcode_resets.py',
                'discovery.py', 'dashboard.html', 'VERSION')
STATIC_RESOURCES = (
    'docs/CONFIGURATION.md', 'docs/DEPLOYMENT.md', 'docs/COMPATIBILITY.md', 'docs/RELEASING.md',
    'docs/QUICKSTART.zh-CN.md', '.github/FUNDING.yml',
    'skills/ai-ink-deploy/SKILL.md', 'skills/ai-ink-deploy/agents/openai.yaml',
    'docs/ci.example.yml', 'LICENSES/Go.txt',
    'tools/scan_public.py', 'tools/export_public.py', 'tools/build_release.py',
    'tools/create_promo_assets.py',
    'diagram/ai-ink-dashboard/kindle-interface.svg', 'diagram/ai-ink-dashboard/kindle-interface.png',
    'diagram/ai-ink-dashboard/mac-kindle-link.svg', 'diagram/ai-ink-dashboard/mac-kindle-link.png',
)


def export(root, output):
    if output.exists():
        raise ValueError('Use a new empty export destination')
    sources = root / 'mac-server' if (root / 'mac-server').is_dir() else root
    mapping = [(root / name, Path(name)) for name in ROOT_FILES]
    mapping += [(sources / name, Path('mac-server') / name) for name in SERVER_FILES]
    mapping += [(root / name, Path(name)) for name in STATIC_RESOURCES]
    for folder, suffixes in [('kindle', {'.go', '.mod', '.js', '.sh', '.xml'}),
                             ('tests', {'.py', '.cjs'})]:
        mapping += [(path, path.relative_to(root)) for path in (root / folder).rglob('*')
                    if path.is_file() and path.suffix in suffixes and '__pycache__' not in path.parts]
    for source, relative in mapping:
        if source.is_symlink() or not source.is_file():
            raise ValueError('Missing or symlinked public source: ' + str(relative))
        destination = output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    report = scan(output)
    if not report['ok']:
        raise ValueError('Public export failed privacy scan: ' + str(report['findings']))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(export(ROOT, args.output.resolve()))


if __name__ == '__main__':
    main()
