"""Read aggregate outcomes since a screen-saver session began; never select titles."""
import copy
import math
import sqlite3
import threading
import time
from pathlib import Path


def parse_since(raw, now=None):
    now = time.time() if now is None else now
    value = float(raw)
    if not math.isfinite(value) or not now - 31 * 86400 <= value <= now + 60:
        raise ValueError('Invalid session start')
    return value


def unavailable():
    return {'available': False}


def aggregate(connection, table, identity, join, where, since, now):
    # Codex records seconds and ZCode records milliseconds; do not use poll/update timestamps.
    ended = '(CASE WHEN u.completed_at>100000000000 THEN u.completed_at/1000.0 ELSE u.completed_at END)'
    query = '''SELECT
      COUNT(DISTINCT CASE WHEN u.status='completed' THEN ''' + identity + ''' END),
      COUNT(DISTINCT CASE WHEN u.status IN ('failed','error') THEN ''' + identity + ''' END),
      COUNT(DISTINCT CASE WHEN u.status IN ('interrupted','cancelled','canceled') THEN ''' + identity + ''' END),
      COUNT(DISTINCT CASE WHEN u.status IN ('failed','error','interrupted','cancelled','canceled') THEN ''' + identity + ''' END),
      SUM(CASE WHEN u.status='completed' THEN 1 ELSE 0 END),
      MAX(CASE WHEN u.status='completed' THEN ''' + ended + ''' END)
      FROM ''' + table + ' u ' + join + ' WHERE ' + where + ' AND ' + ended + '>=? AND ' + ended + '<=?'
    row = list(connection.execute(query, (since, now)).fetchone())
    row[4] = row[4] or 0
    return dict(zip(('completed', 'failed', 'interrupted', 'issues', 'completedRounds', 'lastCompletedAt'), row),
                available=True)


def source_activity(name, since, now, home, codex_home=None, zcode_home=None):
    connection = None
    try:
        codex = Path(codex_home) if codex_home else home / '.codex'
        zcode = Path(zcode_home) if zcode_home else home / '.zcode'
        path = codex / 'state_5.sqlite' if name == 'codex' else zcode / 'cli/db/db.sqlite'
        connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.15)
        connection.execute('PRAGMA query_only=ON')
        deadline = time.monotonic() + .2
        connection.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        if name == 'codex':
            history = codex / 'thread_history_1.sqlite'
            connection.execute('ATTACH DATABASE ? AS history', (history.as_uri() + '?mode=ro',))
            return aggregate(connection, 'history.thread_turns', 'u.thread_id',
                             'JOIN threads s ON s.id=u.thread_id',
                             "COALESCE(s.source,'') NOT LIKE '%subagent%'", since, now)
        return aggregate(connection, 'turn_usage', 'u.session_id', 'JOIN session s ON s.id=u.session_id',
                         "COALESCE(s.parent_id,'')='' AND COALESCE(s.time_deleted,0)=0", since, now)
    except (sqlite3.Error, OSError, ValueError):
        return unavailable()
    finally:
        if connection:
            connection.close()


def read_activity(since, home=None, now=None, codex_home=None, zcode_home=None, enabled_sources=None):
    home = Path(home) if home else Path.home()
    now = time.time() if now is None else now
    enabled = ('codex', 'zcode') if enabled_sources is None else enabled_sources
    disabled = {'available': True, 'completed': 0, 'issues': 0, 'enabled': False}
    return {'since': since, 'checkedAt': now,
            **{name: source_activity(name, since, now, home, codex_home, zcode_home)
               if name in enabled else dict(disabled) for name in ('codex', 'zcode')}}


class ActivityCache:
    """Small bounded cache, used only when a client explicitly asks for a session range."""
    def __init__(self, options=None):
        self.lock = threading.Lock()
        self.entries = {}
        self.options = options or {}

    def get(self, since, version=None):
        with self.lock:
            now = time.monotonic()
            key = (since, version)
            entry = self.entries.get(key)
            if entry and now - entry[0] < 5:
                return copy.deepcopy(entry[1])
            value = read_activity(since, **self.options)
            self.entries = {key: item for key, item in self.entries.items() if now - item[0] < 5}
            if len(self.entries) >= 32:
                self.entries.pop(next(iter(self.entries)))
            self.entries[key] = (now, value)
            return copy.deepcopy(value)
