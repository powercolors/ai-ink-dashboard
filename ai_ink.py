#!/usr/bin/env python3
"""AI Ink Dashboard: configurable Mac server and paired Kindle deployment CLI."""
import argparse
import json
import platform
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if (ROOT / 'mac-server').is_dir():
    sys.path.insert(0, str(ROOT / 'mac-server'))

from app_config import DEFAULTS, ConfigError, load
from deployment import (DeploymentError, PRODUCT, directories, doctor, health, install_mac,
                        make_pair, install_kindle, private_json, launch_plists, detect_codex, labels, digest)


def verified_usb_volume(raw):
    volume = Path(raw).absolute()
    if platform.system() != 'Darwin' or volume.parent != Path('/Volumes'):
        raise DeploymentError('Select a mounted Kindle USB volume under /Volumes on macOS')
    result = subprocess.run(['diskutil', 'info', '-plist', str(volume)], capture_output=True, timeout=8, check=True)
    value = plistlib.loads(result.stdout)
    if value.get('MountPoint') != str(volume) or value.get('Internal', True) or \
            str(value.get('BusProtocol', '')).lower() != 'usb':
        raise DeploymentError('Refusing a volume which is not an external USB device')
    return volume


def verify_manifest(root):
    manifest = json.loads((root / 'MANIFEST.json').read_text())
    if manifest.get('product') != PRODUCT:
        raise DeploymentError('Not an AI Ink release')
    for name, sha in manifest['files'].items():
        path = root / name
        if Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink() or \
                not path.is_file() or digest(path) != sha:
            raise DeploymentError('Release verification failed: ' + name)
    return {'verified': True, 'version': manifest['version'], 'files': len(manifest['files'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, help='User configuration; config.json or defaults used when absent')
    parser.add_argument('--json', action='store_true', help='Machine-readable output, never credentials')
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='Create a configurable local profile')
    init.add_argument('--output', type=Path, default=ROOT / 'config.json')
    commands.add_parser('validate', help='Validate the selected profile without mutations')
    commands.add_parser('doctor', help='Read-only environment checks')
    install = commands.add_parser('install-mac', help='Install or update owned user LaunchAgents')
    install.add_argument('--dry-run', action='store_true')
    install.add_argument('--no-start', action='store_true', help='Stage installation without activating services')
    install.add_argument('--python', type=Path)
    commands.add_parser('status', help='Read the configured service health')
    build = commands.add_parser('build-client', help='Build an unpaired client when deploying from a source clone')
    build.add_argument('--go', help='Go 1.23.x compiler path')
    commands.add_parser('uninstall-mac', help='Stop owned services; retain private runtime and backups')
    pair = commands.add_parser('pair-kindle', help='Generate a private per-user paired client')
    pair.add_argument('--output', type=Path, required=True)
    usb = commands.add_parser('install-kindle', help='Install the paired client onto a Kindle USB volume')
    usb.add_argument('--package', type=Path, required=True)
    usb.add_argument('--volume', type=Path, required=True)
    usb.add_argument('--apply-preferences', action='store_true', help='Explicitly apply configured device preferences during an update')
    usb.add_argument('--allow-untested-profile', action='store_true')
    eject = commands.add_parser('eject', help='Safely eject the selected USB device')
    eject.add_argument('--volume', required=True)
    commands.add_parser('verify-release', help='Verify the release file hashes (not a publisher signature)')
    worker = commands.add_parser('_usb-worker', help=argparse.SUPPRESS)
    worker.add_argument('--package', type=Path, required=True)
    worker.add_argument('--volume', type=Path, required=True)
    worker.add_argument('--apply-preferences', action='store_true')
    args = parser.parse_args()
    try:
        independent = args.command in ('init', 'verify-release', 'build-client', '_usb-worker')
        selected = args.config or ROOT / 'config.json'
        if args.config and not args.config.is_file() and not independent:
            raise DeploymentError('The selected configuration file does not exist')
        config = load(selected if selected.is_file() else None) if not independent else DEFAULTS
        if args.command == 'init':
            if args.output.exists():
                raise DeploymentError('Configuration already exists; edit it instead of overwriting')
            private_json(args.output, DEFAULTS)
            result = {'created': str(args.output)}
        elif args.command == 'validate':
            result = {'valid': True, 'schema_version': config['schema_version']}
        elif args.command == 'doctor':
            result = doctor(config, ROOT)
        elif args.command == 'install-mac':
            if args.dry_run:
                result = {'plan': True, 'runtime_dir': str(directories(config)[0]),
                          'jobs': launch_plists(config, args.python or sys.executable, detect_codex(config)),
                          'account_query_opt_in': config['mac']['zcode_account_queries']}
            else:
                result = install_mac(config, ROOT, activate=not args.no_start, python=args.python)
        elif args.command == 'status':
            result = health(config)
        elif args.command == 'build-client':
            client = ROOT / 'kindle-client'
            command = [sys.executable, str(ROOT / 'prepare_native.py'), '--public', '--output', str(client)]
            if args.go:
                command += ['--go', args.go]
            subprocess.run(command, check=True, capture_output=True)
            (client / 'documents').mkdir(exist_ok=True)
            for name in ('codex-start-dashboard.sh', 'codex-stop-dashboard.sh'):
                (client / name).replace(client / 'documents' / name)
            result = {'built': True, 'paired': False, 'client_dir': str(client)}
        elif args.command == 'uninstall-mac':
            runtime, _ = directories(config)
            marker = runtime / 'installation.json'
            if not marker.is_file() or json.loads(marker.read_text()).get('product') != PRODUCT:
                raise DeploymentError('No owned installation found for this profile')
            domain = 'gui/' + str(__import__('os').getuid())
            backup = runtime / 'backups/uninstalled-agents'
            backup.mkdir(parents=True, mode=0o700, exist_ok=True)
            for label in json.loads(marker.read_text())['labels']:
                path = Path.home() / 'Library/LaunchAgents' / (label + '.plist')
                if path.exists():
                    entry = plistlib.loads(path.read_bytes())
                    if entry.get('WorkingDirectory') != str(runtime):
                        raise DeploymentError('Refusing to unload an unowned LaunchAgent')
                    subprocess.run(['launchctl', 'bootout', domain + '/' + label], capture_output=True)
                    path.replace(backup / path.name)
            result = {'uninstalled': True, 'private_runtime_retained': str(runtime)}
        elif args.command == 'pair-kindle':
            result = make_pair(config, ROOT, args.output)
        elif args.command == 'install-kindle':
            volume = verified_usb_volume(args.volume)
            manifest = json.loads((args.package / 'private-package.json').read_text())
            if manifest['profile'] != 'pw3' and not args.allow_untested_profile:
                raise DeploymentError('Custom profile requires explicit --allow-untested-profile after compatibility review')
            cmd = [sys.executable, str(Path(__file__).resolve()), '--json', '_usb-worker',
                   '--package', str(args.package.resolve()), '--volume', str(volume)]
            if args.apply_preferences:
                cmd.append('--apply-preferences')
            # Some Kindle USB filesystems can hang in open(); bound the entire worker.
            completed = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            response = json.loads(completed.stdout)
            if completed.returncode or not response.get('ok'):
                raise DeploymentError(response.get('error', 'USB transfer failed'))
            result = response['result']
        elif args.command == '_usb-worker':
            result = install_kindle(args.package, args.volume, args.apply_preferences)
        elif args.command == 'eject':
            volume = verified_usb_volume(args.volume)
            subprocess.run(['diskutil', 'eject', str(volume)], check=True, capture_output=True, timeout=12)
            result = {'ejected': True}
        else:
            result = verify_manifest(ROOT)
        output = {'ok': True, 'result': result}
        code = 0
    except subprocess.TimeoutExpired:
        output = {'ok': False, 'error': 'Operation timed out. Stop retries; reconnect USB or use Finder with read-back verification.'}
        code = 3
    except (ConfigError, DeploymentError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        # Never print child stdout/stderr or config values; provider errors can contain secrets.
        output = {'ok': False, 'error': str(error) if isinstance(error, (ConfigError, DeploymentError)) else type(error).__name__}
        code = 2
    print(json.dumps(output, ensure_ascii=False, indent=None if args.json else 2))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
