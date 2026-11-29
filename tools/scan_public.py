#!/usr/bin/env python3
"""Fail closed on private deployment files and common secret/personal data markers."""
import argparse
import json
import re
from pathlib import Path

FORBIDDEN_NAMES = {'.local-access.json', 'pairing.json', 'config.json', 'private-package.json',
                   '.DS_Store', '.zcode-reset-status.json'}
FORBIDDEN_PARTS = {'.git', '__pycache__', '.native-package', '.autostart-backup', '.kindle-jailbreak',
                   '.logs', '.private', 'node_modules'}
PATTERNS = {
    'personal-home': re.compile(rb'/Users/[A-Za-z0-9_.-]+/'),
    'private-key': re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'provider-token': re.compile(rb'\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}|sk-[A-Za-z0-9_-]{24,}|tvly-[A-Za-z0-9_-]{20,})'),
    'literal-pairing-token': re.compile(rb'"(?:session|discoveryKey)"\s*:\s*"[A-Za-z0-9_-]{24,}"'),
}


def scan(root, private_values=()):
    root = Path(root)
    findings, count = [], 0
    for path in sorted(root.rglob('*')):
        name = str(path.relative_to(root))
        if path.is_symlink():
            findings.append({'file': name, 'rule': 'symlink'}); continue
        if not path.is_file():
            continue
        count += 1
        if path.name in FORBIDDEN_NAMES or set(path.relative_to(root).parts) & FORBIDDEN_PARTS or path.suffix in ('.log', '.sqlite', '.sqlite3', '.db', '.pyc', '.plist'):
            findings.append({'file': name, 'rule': 'private-artifact'})
        raw = path.read_bytes()
        for rule, pattern in PATTERNS.items():
            if pattern.search(raw):
                findings.append({'file': name, 'rule': rule})
        if any(value and value in raw for value in private_values):
            findings.append({'file': name, 'rule': 'local-private-reference'})
    return {'ok': not findings, 'files_scanned': count, 'findings': findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    result = scan(args.directory)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
