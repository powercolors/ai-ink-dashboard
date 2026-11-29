#!/usr/bin/env python3
"""Read-only Mac data service for the Kindle-local status application."""
import argparse
import hmac
import json
import queue
import secrets
import shutil
import subprocess
import threading
import time
import os
import select
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.parse import parse_qs
from http.cookies import SimpleCookie
from task_status import read_tasks
from task_activity import ActivityCache, parse_since
from zcode_resets import cached_status
from discovery import start_discovery, answer, pairing_key, PROTOCOL
from app_config import load as load_config, expanded, timezone_offset


class BoundedHTTPServer(ThreadingHTTPServer):
    """Bound slow clients and persistent subscribers without blocking API work."""
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, *args, max_workers=12, max_streams=4, request_timeout=8, **kwargs):
        self.worker_slots = threading.BoundedSemaphore(max_workers)
        self.stream_slots = threading.BoundedSemaphore(max_streams)
        self.request_timeout = request_timeout
        self.client_lock = threading.Lock()
        self.last_client_api = None
        self.last_client_push = None
        self.last_client_auth_failure = None
        self.active_streams = {}
        super().__init__(*args, **kwargs)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(self.request_timeout)
        return connection, address

    def process_request(self, request, address):
        if not self.worker_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.worker_slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.worker_slots.release()

    def note_client(self, kind, address):
        if address in ('127.0.0.1', '::1'):
            return
        with self.client_lock:
            value = {'address': address, 'at': int(time.time())}
            if kind == 'api':
                self.last_client_api = value
            elif kind == 'events':
                self.last_client_push = value
            elif kind == 'auth-failure':
                self.last_client_auth_failure = value

    def diagnostics(self):
        with self.client_lock:
            return {'lastClientSnapshot': self.last_client_api,
                    'lastClientPush': self.last_client_push,
                    'lastClientAuthFailure': self.last_client_auth_failure,
                    'activePushClients': dict(self.active_streams)}


def stream_task_changes(handler, tasks, check_interval=5, heartbeat=60):
    server = handler.server
    if not server.stream_slots.acquire(blocking=False):
        handler.send_error(429, 'Too many event subscriptions')
        return
    address = handler.client_address[0]
    with server.client_lock:
        server.active_streams[address] = server.active_streams.get(address, 0) + 1
    try:
        handler.send_response(200)
        handler.send_header('Content-Type', 'text/event-stream')
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('Connection', 'close')
        handler.end_headers()
        handler.close_connection = True
        version = None
        last_send = time.monotonic()
        while True:
            latest = tasks.wait_change(version, min(check_interval, heartbeat))
            if latest != version:
                packet = 'event: tasks\ndata: ' + json.dumps({'version': latest}) + '\n\n'
                version = latest
            elif time.monotonic() - last_send >= heartbeat:
                packet = ': keepalive\n\n'
            else:
                # Detect a departed client without sending extra Wi-Fi traffic.
                readable, _, _ = select.select([handler.connection], [], [], 0)
                if readable and not handler.connection.recv(1, socket.MSG_PEEK):
                    return
                continue
            handler.wfile.write(packet.encode('ascii'))
            handler.wfile.flush()
            last_send = time.monotonic()
    except (OSError, ValueError):
        return
    finally:
        with server.client_lock:
            remaining = server.active_streams.get(address, 1) - 1
            if remaining:
                server.active_streams[address] = remaining
            else:
                server.active_streams.pop(address, None)
        server.stream_slots.release()


def read_limits(executable):
    process = subprocess.Popen(
        [executable, "app-server", "--listen", "stdio://"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True,
    )
    messages = queue.Queue()

    def receive():
        for line in process.stdout:
            try:
                messages.put(json.loads(line))
            except ValueError:
                continue
        messages.put(None)

    threading.Thread(target=receive, daemon=True).start()

    def request(payload, expected_id=None):
        process.stdin.write(json.dumps(payload) + "\n")
        process.stdin.flush()
        if expected_id is None:
            return
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            response = messages.get(timeout=max(0.1, deadline - time.monotonic()))
            if response is None:
                raise RuntimeError("Codex connection closed")
            if response.get("id") == expected_id:
                if "error" in response:
                    raise RuntimeError("Codex quota request failed")
                return response.get("result") or {}
        raise TimeoutError("Codex quota request timed out")

    try:
        request({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "kindle-quota-local", "version": "0.1.0"},
            "capabilities": {"experimentalApi": True},
        }}, 1)
        request({"method": "initialized", "params": {}})
        return request({"id": 2, "method": "account/rateLimits/read", "params": None}, 2)
    finally:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        process.stdin.close()
        process.stdout.close()


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def sanitize(result):
    """Allowlist display values; never publish account or credit identifiers."""
    limits = result.get("rateLimits") or {}
    windows = []
    for key in ("primary", "secondary"):
        item = limits.get(key)
        if not isinstance(item, dict):
            continue
        minutes = item.get("windowDurationMins")
        labels = {300: "5 小时额度", 10080: "每周额度", 43200: "30 天额度"}
        label = labels.get(minutes)
        if label is None:
            if number(minutes) and minutes > 0:
                label = "%g 小时额度" % (minutes / 60)
            else:
                label = "主要额度" if key == "primary" else "额外额度"
        used = item.get("usedPercent")
        reset = item.get("resetsAt")
        windows.append({
            "label": label,
            "windowDurationMins": minutes if number(minutes) else None,
            "remaining": round(max(0, min(100, 100 - used)), 1)
            if number(used) and 0 <= used <= 100 else None,
            "resetsAt": reset if number(reset) and reset > 0 else None,
        })
    inventory = result.get("rateLimitResetCredits")
    count, expiries = None, []
    if isinstance(inventory, dict):
        candidate = inventory.get("availableCount")
        if isinstance(candidate, int) and not isinstance(candidate, bool) and candidate >= 0:
            count = candidate
        for credit in inventory.get("credits") or []:
            if not isinstance(credit, dict) or credit.get("status") != "available":
                continue
            expiry = credit.get("expiresAt")
            if number(expiry) and expiry > time.time():
                expiries.append(expiry)
    return {
        "windows": windows,
        "resets": {"available": count, "expiries": sorted(expiries)},
        "updatedAt": int(time.time()),
    }


class Snapshot:
    def __init__(self, executable, interval):
        self.executable, self.interval = executable, interval
        self.lock = threading.Lock()
        self.value = {"windows": [], "resets": {"available": None, "expiries": []},
                      "updatedAt": None}
        self.failed = False

    def run(self):
        while True:
            try:
                value = sanitize(read_limits(self.executable))
                with self.lock:
                    self.value, self.failed = value, False
                print("Quota refreshed", flush=True)
            except Exception:
                # Raw provider errors can contain sensitive data; keep them private.
                with self.lock:
                    self.failed = True
                print("Quota unavailable; will retry", flush=True)
            time.sleep(self.interval)

    def get(self):
        with self.lock:
            value = dict(self.value)
            value["error"] = self.failed
        value["serverTime"] = int(time.time())
        value["stale"] = not value["updatedAt"] or time.time() - value["updatedAt"] > 300
        return value


class TaskSnapshot:
    def __init__(self, options=None):
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.value = None
        self.zcode_state = None
        self.epoch = secrets.token_hex(8)
        self.sequence = 0
        self.signature = None
        self.options = options

    def publish(self, value):
        semantic = {}
        for name in ('codex', 'zcode'):
            board = (value or {}).get(name) or {}
            semantic[name] = {key: board.get(key) for key in ('available', 'counts', 'total')}
            semantic[name]['tasks'] = [{key: row.get(key) for key in
                ('title', 'status', 'startedAt', 'finishedAt', 'durationApproximate')}
                for row in board.get('tasks', [])]
        signature = json.dumps(semantic, sort_keys=True)
        with self.changed:
            self.value = value
            if signature != self.signature:
                self.signature = signature
                self.sequence += 1
                self.changed.notify_all()

    def wait_change(self, version, timeout=60):
        with self.changed:
            self.changed.wait_for(lambda: version != self.version(), timeout)
            return self.version()

    def version(self):
        return self.epoch + ':' + str(self.sequence)

    def run(self):
        while True:
            try:
                value = read_tasks(**self.options) if self.options else read_tasks()
                zcode = value.get('zcode') or {}
                state = (zcode.get('available'), zcode.get('counts', {}))
                if state != self.zcode_state:
                    self.zcode_state = state
                    print('ZCode task states: ' + json.dumps(
                        {'available': state[0], 'counts': state[1]}, sort_keys=True), flush=True)
                self.publish(value)
            except Exception:
                self.publish(None)
            time.sleep(self.options.get('interval', 10) if self.options else 10)

    def get(self):
        with self.lock:
            return self.value


class ZCodeResetSnapshot:
    def __init__(self):
        self.lock = threading.Lock()
        self.retry = threading.Event()
        self.reader = None
        self.permission_required = False
        self.primed = False
        self.value = {'available': False, 'groups': [], 'updatedAt': None, 'error': 'loading'}

    def refresh(self):
        permission_required = False
        try:
            value = cached_status()
        except Exception:
            value = {'available': False, 'groups': [], 'updatedAt': None, 'error': 'unavailable'}
        with self.lock:
            self.value = value
        self.permission_required = permission_required
        self.primed = True
        print('ZCode reset status: ' + ('ready' if value['available'] else value['error']), flush=True)

    def run(self):
        if not self.primed:
            self.refresh()
        while True:
            # A denied/expired OS prompt is not retried in the background.
            self.retry.wait(10)
            self.retry.clear()
            self.refresh()

    def get(self):
        with self.lock:
            return self.value


def local_access():
    path = Path(__file__).with_name('.local-access.json')
    if path.exists():
        data = json.loads(path.read_text())
        if (isinstance(data.get('code'), str) and len(data['code']) == 6
                and data['code'].isdigit() and isinstance(data.get('session'), str)
                and len(data['session']) >= 24):
            path.chmod(0o600)
            return data['code'], data['session']
        raise RuntimeError('Invalid local access settings')
    code, token = str(secrets.randbelow(900000) + 100000), secrets.token_urlsafe(24)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump({'code': code, 'session': token}, stream)
    return code, token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', help='User-owned JSON configuration')
    parser.add_argument("--host", help="Override configured listening interface")
    parser.add_argument("--port", type=int)
    parser.add_argument("--codex", help="Absolute Codex executable path for login services")
    parser.add_argument("--interval", type=int)
    args = parser.parse_args()
    config = load_config(args.config)
    settings = config['mac']
    args.host = args.host or settings['listen_host']
    args.port = args.port or settings['http_port']
    args.interval = args.interval or settings['quota_interval_seconds']
    if args.interval < 60:
        parser.error("interval must be at least 60 seconds")
    executable = (args.codex or settings['codex_executable'] or shutil.which("codex")) if 'codex' in settings['enabled_sources'] else None
    page_path = Path(__file__).with_name("dashboard.html")
    access_code, session_token = local_access()
    attempts = {}
    attempts_lock = threading.Lock()
    snapshot = Snapshot(executable, args.interval)
    source_options = {'codex_home': expanded(settings['codex_home']),
                      'zcode_home': expanded(settings['zcode_home']),
                      'enabled_sources': settings['enabled_sources']}
    tasks = TaskSnapshot({**source_options, 'interval': settings['task_interval_seconds']})
    activity = ActivityCache(source_options)
    zcode_resets = ZCodeResetSnapshot()
    login_page = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kindle 额度屏</title><body style="font-family:sans-serif;padding:32px;font-size:24px">
<h1>CODEX 额度</h1><p>输入 Mac 上显示的 6 位访问码</p>
<form method="post" action="/unlock"><input name="code" type="tel" inputmode="numeric"
 pattern="[0-9]{6}" maxlength="6" autocomplete="off" required
 style="font-size:36px;width:220px;padding:12px;border:2px solid black">
<p><button style="font-size:26px;padding:12px 28px;background:white;border:2px solid black">打开额度屏</button></p></form>
<p style="font-size:18px">仅查看额度，不兑换重置卡。</p></body></html>'''.encode()

    class Handler(BaseHTTPRequestHandler):
        def authorized(self):
            try:
                cookies = SimpleCookie(self.headers.get("Cookie", ""))
                value = cookies["kindle_session"].value if "kindle_session" in cookies else ""
                return hmac.compare_digest(value, session_token)
            except Exception:
                return False

        def do_POST(self):
            if urlsplit(self.path).path == '/zcode-retry':
                if not self.authorized():
                    self.send_error(403)
                    return
                if not settings['zcode_account_queries']:
                    self.send_error(409, 'ZCode account queries are disabled')
                    return
                zcode_resets.retry.set()
                retry = Path(__file__).with_name('.zcode-reset-retry')
                retry.touch(mode=0o600)
                self.send_response(204)
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            if urlsplit(self.path).path != "/unlock":
                self.send_error(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 256:
                    self.send_error(400)
                    return
                fields = parse_qs(self.rfile.read(length).decode("ascii"))
                code = fields.get("code", [""])[0]
                code.encode("ascii")
            except (ValueError, UnicodeError):
                self.send_error(400)
                return
            with attempts_lock:
                address = self.client_address[0]
                recent = [t for t in attempts.get(address, []) if time.monotonic()-t < 60]
                if len(recent) >= 8:
                    self.send_error(429, "Wait one minute before trying again")
                    return
                if not hmac.compare_digest(code, access_code):
                    attempts[address] = recent + [time.monotonic()]
                    self.send_error(403, "Incorrect code; go back and try again")
                    return
                attempts.pop(address, None)
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", "kindle_session=%s; Path=/; HttpOnly; SameSite=Strict" % session_token)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/discover':
                nonce = parse_qs(urlsplit(self.path).query).get('nonce', [''])[0]
                body = answer(json.dumps({'protocol': PROTOCOL, 'nonce': nonce}), pairing_key(session_token), args.port)
                if body is None:
                    self.send_error(400)
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(body)
                return
            if path not in ("/", "/api", "/events", "/diagnostics", "/health"):
                self.send_error(404)
                return
            if not self.authorized():
                self.server.note_client('auth-failure', self.client_address[0])
                if path in ("/api", "/events", "/diagnostics", "/health"):
                    self.send_error(403)
                    return
                body, kind = login_page, "text/html; charset=utf-8"
            elif path == '/events':
                self.server.note_client('events', self.client_address[0])
                stream_task_changes(self, tasks)
                return
            elif path == '/health':
                version_file = Path(__file__).with_name('VERSION')
                body = json.dumps({'ok': True, 'product': 'ai-ink-dashboard',
                                   'version': version_file.read_text().strip() if version_file.is_file() else 'dev'}).encode()
                kind = 'application/json'
            elif path == '/diagnostics':
                body = json.dumps(self.server.diagnostics()).encode()
                kind = 'application/json'
            elif path == "/api":
                session_since = parse_qs(urlsplit(self.path).query).get('since')
                if session_since is not None:
                    try:
                        if len(session_since) != 1:
                            raise ValueError('Duplicate session start')
                        session_since = parse_since(session_since[0])
                    except (ValueError, OverflowError):
                        self.send_error(400, 'Invalid session start')
                        return
                self.server.note_client('api', self.client_address[0])
                value = snapshot.get()
                value['taskBoards'] = tasks.get()
                if not settings['show_task_titles'] and value['taskBoards']:
                    value['taskBoards'] = json.loads(json.dumps(value['taskBoards']))
                    for name in ('codex', 'zcode'):
                        for index, task in enumerate((value['taskBoards'].get(name) or {}).get('tasks', [])):
                            task['title'] = '任务 ' + str(index + 1)
                value['timezoneOffsetSeconds'] = timezone_offset(settings['timezone'])
                value['codexQuotaAvailable'] = bool(executable)
                if session_since is not None:
                    value['sessionActivity'] = activity.get(session_since, tasks.version())
                resets = dict(zcode_resets.get())
                value['zcodeQuota'] = resets.pop('quota', None)
                value['zcodeResets'] = resets
                body = json.dumps(value, ensure_ascii=False).encode()
                kind = "application/json; charset=utf-8"
            else:
                body, kind = page_path.read_bytes(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass  # Do not write the private page URL to access logs.

    server = BoundedHTTPServer((args.host, args.port), Handler)
    discovery_socket = start_discovery(session_token, args.port, settings['discovery_port'], args.host)
    print("KINDLE_URL=http://%s:%s" % (args.host, args.port), flush=True)
    print('Local display credentials loaded; values omitted from logs.', flush=True)
    if executable:
        threading.Thread(target=snapshot.run, daemon=True).start()
    threading.Thread(target=tasks.run, daemon=True).start()
    if settings['zcode_account_queries']:
        threading.Thread(target=zcode_resets.run, daemon=True).start()
    else:
        zcode_resets.value = {'available': False, 'groups': [], 'updatedAt': None, 'error': 'disabled'}
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        discovery_socket.close()
        server.server_close()


if __name__ == "__main__":
    main()
