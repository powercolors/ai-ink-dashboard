"""Read minimal task metadata from local app databases, never conversation bodies."""
import datetime
import json
import os
import sqlite3
import time
from pathlib import Path


STATUS = {
    "inProgress": "running", "running": "running", "in_progress": "running",
    "completed": "completed", "failed": "failed", "error": "failed",
    "interrupted": "interrupted", "cancelled": "interrupted", "canceled": "interrupted",
    "waiting_for_input": "waiting", "awaiting_approval": "waiting", "waiting": "waiting",
    "queued": "queued", "paused": "paused", "idle": "idle",
}
_zcode_observed = {}
_zcode_last_poll = 0


def process_alive(pid):
    try:
        if int(pid) <= 0:
            return False
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (ProcessLookupError, TypeError, ValueError, OSError):
        return False


class ZCodeLifecycle:
    """Incrementally read only lifecycle fields; never retain log messages/context."""
    events = {'turn.started': 'running', 'turn.completed': 'completed',
              'turn.failed': 'failed'}

    def __init__(self):
        self.root = None
        self.offsets = {}
        self.latest = {}

    def read(self, root):
        root = Path(root)
        if root != self.root:
            self.root, self.offsets, self.latest = root, {}, {}
        paths = sorted(root.glob('zcode-????-??-??.jsonl'))[-7:]
        for path in paths:
            try:
                stat = path.stat()
                identity, offset = self.offsets.get(path, (None, 0))
                if identity != stat.st_ino or offset > stat.st_size:
                    offset = 0
                with path.open('rb') as source:
                    # Bound initial reads after a restart; subsequent polls read only new bytes.
                    if stat.st_size - offset > 16 * 1024 * 1024:
                        source.seek(stat.st_size - 16 * 1024 * 1024)
                        source.readline()
                    else:
                        source.seek(offset)
                    while True:
                        position = source.tell()
                        line = source.readline()
                        if not line or not line.endswith(b'\n'):
                            source.seek(position)
                            break
                        try:
                            record = json.loads(line)
                            event = record.get('event')
                            session = record.get('sessionId')
                            if event not in self.events or not isinstance(session, str):
                                continue
                            stamp = datetime.datetime.fromisoformat(
                                record['timestamp'].replace('Z', '+00:00')).timestamp()
                            if stamp > time.time() + 60:
                                continue
                            status = self.events[event]
                            if event == 'turn.failed' and record.get('status') == 'cancelled':
                                status = 'interrupted'
                            old = self.latest.get(session)
                            if not old or stamp >= old[1]:
                                self.latest[session] = (status, stamp)
                        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                            continue
                    self.offsets[path] = (stat.st_ino, source.tell())
            except OSError:
                continue
        self.offsets = {p: v for p, v in self.offsets.items() if p in paths}
        if len(self.latest) > 4096:
            self.latest = dict(sorted(self.latest.items(), key=lambda x: x[1][1])[-4096:])
        return self.latest


_zcode_lifecycle = ZCodeLifecycle()


def zcode_live_sessions(root):
    """Runtime presence alone means an open session, not a running turn.

    ZCode writes turn_usage at the END of a turn. Its start/end log events,
    cross-checked with the owning process, supply the missing live state.
    """
    database = root / 'db/db.sqlite'
    if not database.is_file():
        return {}, set()
    connection = None
    try:
        connection = sqlite3.connect(database.as_uri() + '?mode=ro', uri=True, timeout=1)
        connection.execute('PRAGMA query_only=ON')
        rows = connection.execute('''
            WITH latest AS (
              SELECT session_id,status,started_at,completed_at,
                ROW_NUMBER() OVER(PARTITION BY session_id ORDER BY started_at DESC,turn_id DESC) n
              FROM turn_usage
            )
            SELECT s.id,s.title,s.parent_id,s.time_archived,s.time_deleted,
                   s.time_updated,s.last_outcome,t.status,t.started_at,t.completed_at
            FROM session s LEFT JOIN latest t ON t.session_id=s.id AND t.n=1
        ''').fetchall()
        presence = {}
        for session, pid in connection.execute('SELECT session_id,process_id FROM session_runtime_presence'):
            presence[session] = presence.get(session, False) or process_alive(pid)
        events = _zcode_lifecycle.read(root / 'log')
        result, excluded = {}, set()
        now = int(time.time())
        for session, title, parent, archived, deleted, updated, outcome, turn_status, started, completed in rows:
            if parent or archived or deleted:
                excluded.add(session)
                continue
            # Older imported sessions have neither lifecycle nor usage records.
            # Preserve their task-index status rather than inventing an idle state.
            status = turn_status or outcome
            changed = seconds(completed) or seconds(started) or seconds(updated) or 0
            start = seconds(started)
            finished = completed
            event = events.get(session)
            # Compare in milliseconds before rounding to avoid losing start/end ordering.
            terminal_ms = completed or 0
            if event and event[1] * 1000 > terminal_ms:
                status, stamp = event
                changed = int(stamp)
                start = int(stamp) if status == 'running' else None
                finished = None if status == 'running' else stamp
            if STATUS.get(status) == 'running':
                if presence.get(session):
                    changed = now  # A live long-running turn must not expire after 24 hours.
                else:
                    status = 'interrupted'
            result[session] = (title, status, changed, start, False, finished)
        return result, excluded
    except (sqlite3.Error, OSError, ValueError):
        return {}, set()
    finally:
        if connection:
            connection.close()


def seconds(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return int(value / 1000 if value > 100000000000 else value)


def board(rows):
    tasks = []
    counts = {}
    for row in rows:
        title, raw_status, updated = row[:3]
        started_at = seconds(row[3]) if len(row) > 3 else None
        approximate = bool(row[4]) if len(row) > 4 else False
        status = STATUS.get(raw_status, "unknown")
        changed_at = seconds(updated)
        if status == 'running' and changed_at and time.time() - changed_at > 86400:
            status = 'unconfirmed'
        counts[status] = counts.get(status, 0) + 1
        title = " ".join(str(title or "未命名任务").split())[:100]
        item = {"title": title, "status": status, "updatedAt": changed_at}
        if status == 'running':
            item['startedAt'] = started_at if started_at and 0 < started_at <= time.time() + 60 else None
            item['durationApproximate'] = approximate
        elif status in ('completed', 'failed', 'interrupted') and len(row) > 5:
            finished = row[5]
            if isinstance(finished, (int, float)) and not isinstance(finished, bool) and finished > 0:
                item['finishedAt'] = finished / 1000 if finished > 100000000000 else finished
        tasks.append(item)
    priority = {"running": 0, "waiting": 1, "queued": 2, "failed": 3}
    # Keep historical errors from permanently displacing newer finished tasks.
    recent = sorted(tasks, key=lambda x: x["updatedAt"] or 0, reverse=True)
    live = [x for x in recent if x["status"] in ("running", "waiting", "queued")]
    other = [x for x in recent if x["status"] not in ("running", "waiting", "queued")]
    live.sort(key=lambda x: priority[x["status"]])
    return {"tasks": (live + other)[:3], "counts": counts,
            "total": len(tasks), "available": True, "checkedAt": int(time.time())}


def unavailable():
    return {"tasks": [], "counts": {}, "total": None, "available": False,
            "checkedAt": int(time.time())}


def codex_tasks(home=None):
    root = Path(home) if home else Path.home() / ".codex"
    state, history = root / "state_5.sqlite", root / "thread_history_1.sqlite"
    if not state.is_file() or not history.is_file():
        return unavailable()
    connection = None
    try:
        connection = sqlite3.connect(state.as_uri() + "?mode=ro", uri=True, timeout=1)
        connection.execute("ATTACH DATABASE ? AS history", (history.as_uri() + "?mode=ro",))
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute('''
            WITH latest AS (
              SELECT thread_id, status, started_at, completed_at,
                ROW_NUMBER() OVER (PARTITION BY thread_id
                  ORDER BY COALESCE(started_at, 0) DESC, rollout_ordinal DESC) AS n
              FROM history.thread_turns
            )
            SELECT COALESCE(NULLIF(t.name, ''), t.title), h.status,
                   MAX(t.updated_at, COALESCE(h.completed_at, h.started_at, 0)), h.started_at, h.completed_at
            FROM threads t LEFT JOIN latest h ON h.thread_id=t.id AND h.n=1
            WHERE t.archived=0 AND t.source NOT LIKE '%subagent%'
            ORDER BY t.updated_at DESC
        ''').fetchall()
        return board([(title, status, updated, started, False, finished)
                      for title, status, updated, started, finished in rows])
    except (sqlite3.Error, OSError, ValueError):
        return unavailable()
    finally:
        if connection:
            connection.close()


def zcode_tasks(home=None, cli_home=None):
    global _zcode_last_poll
    root = Path(home) if home else Path.home() / ".zcode/v2"
    database = root / "tasks-index.sqlite"
    if not database.is_file():
        _zcode_observed.clear()
        return unavailable()
    connection = None
    try:
        connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=1)
        connection.execute("PRAGMA query_only=ON")
        has_offpeak = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='off_peak_tasks'").fetchone()
        start = 'p.started_at' if has_offpeak else 'NULL'
        join = 'LEFT JOIN off_peak_tasks p ON p.off_peak_task_id=t.off_peak_task_id' if has_offpeak else ''
        rows = connection.execute('''
            SELECT t.title, t.task_status, t.updated_at, t.workspace_key, t.task_id, ''' + start + ''',
                   t.archived,t.deleted
            FROM tasks t ''' + join + '''
            ORDER BY t.updated_at DESC
        ''').fetchall()
        live, excluded = zcode_live_sessions(Path(cli_home) if cli_home else root.parent / 'cli')
        now = int(time.time())
        if now - _zcode_last_poll > 30 or now < _zcode_last_poll:
            _zcode_observed.clear()
        _zcode_last_poll = now
        active_keys, timed_rows, indexed = set(), [], set()
        for title, status, updated, workspace, task_id, official_start, archived, deleted in rows:
            finished = None
            indexed.add(task_id)
            if archived or deleted or task_id in excluded:
                continue
            if task_id in live and live[task_id][1] is not None:
                _, status, updated, official_start, _, finished = live[task_id]
            started, approximate = seconds(official_start), False
            if STATUS.get(status) == 'running' and seconds(updated) and now - seconds(updated) <= 86400:
                key = (workspace, task_id)
                active_keys.add(key)
                if not started:
                    started = _zcode_observed.setdefault(key, now)
                    approximate = True
            timed_rows.append((title, status, updated, started, approximate, finished))
        # A just-created root session may not have reached the task index yet.
        timed_rows.extend(row for task_id, row in live.items()
                          if task_id not in indexed and row[1] is not None)
        for key in list(_zcode_observed):
            if key not in active_keys:
                _zcode_observed.pop(key, None)
        return board(timed_rows)
    except (sqlite3.Error, OSError, ValueError):
        _zcode_observed.clear()
        return unavailable()
    finally:
        if connection:
            connection.close()


def read_tasks(codex_home=None, zcode_home=None, enabled_sources=None, interval=None):
    enabled = ('codex', 'zcode') if enabled_sources is None else enabled_sources
    disabled = {'tasks': [], 'counts': {}, 'total': 0, 'available': True, 'enabled': False}
    return {"codex": codex_tasks(codex_home) if 'codex' in enabled else dict(disabled),
            "zcode": zcode_tasks(Path(zcode_home) / 'v2', Path(zcode_home) / 'cli') if zcode_home and 'zcode' in enabled
            else zcode_tasks() if 'zcode' in enabled else dict(disabled), 'checkedAt': int(time.time())}
