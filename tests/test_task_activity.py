import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from task_activity import ActivityCache, parse_since, read_activity


class TaskActivityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / '.codex').mkdir()
        (self.root / '.zcode/cli/db').mkdir(parents=True)
        self.state = sqlite3.connect(self.root / '.codex/state_5.sqlite')
        self.history = sqlite3.connect(self.root / '.codex/thread_history_1.sqlite')
        self.zcode = sqlite3.connect(self.root / '.zcode/cli/db/db.sqlite')
        for connection in (self.state, self.history, self.zcode):
            self.addCleanup(connection.close)
        self.state.executescript('''
          CREATE TABLE threads(id,source,archived,title);
          INSERT INTO threads VALUES('a','cli',0,'PRIVATE TITLE');
          INSERT INTO threads VALUES('b','cli',1,'ARCHIVED PRIVATE TITLE');
          INSERT INTO threads VALUES('child','subagent',0,'PRIVATE CHILD');
        ''')
        self.history.executescript('''
          CREATE TABLE thread_turns(thread_id,status,started_at,completed_at);
          INSERT INTO thread_turns VALUES('a','completed',800,900);
          INSERT INTO thread_turns VALUES('a','completed',950,1001);
          INSERT INTO thread_turns VALUES('a','completed',1010,1020);
          INSERT INTO thread_turns VALUES('b','completed',1100,1150);
          INSERT INTO thread_turns VALUES('child','completed',1100,1150);
          INSERT INTO thread_turns VALUES('a','failed',1150,1170);
          INSERT INTO thread_turns VALUES('a','interrupted',1170,1180);
          INSERT INTO thread_turns VALUES('a','inProgress',1190,NULL);
          INSERT INTO thread_turns VALUES('a','completed',1200,1300);
        ''')
        self.zcode.executescript('''
          CREATE TABLE session(id,parent_id,time_archived,time_deleted,title);
          CREATE TABLE turn_usage(session_id,status,started_at,completed_at);
          INSERT INTO session VALUES('z',NULL,NULL,NULL,'PRIVATE ZCODE TITLE');
          INSERT INTO session VALUES('zchild','z',NULL,NULL,'PRIVATE ZCODE CHILD');
          INSERT INTO session VALUES('deleted',NULL,NULL,1,'PRIVATE DELETED');
          INSERT INTO turn_usage VALUES('z','completed',990000,1001000);
          INSERT INTO turn_usage VALUES('z','completed',1010000,1020000);
          INSERT INTO turn_usage VALUES('z','error',1100000,1150000);
          INSERT INTO turn_usage VALUES('zchild','completed',1100000,1150000);
          INSERT INTO turn_usage VALUES('deleted','completed',1100000,1150000);
        ''')

    def test_distinct_tasks_true_completion_time_and_no_content(self):
        # Scale the fixture to modern epochs so millisecond normalization is realistic.
        base = 1795600000
        self.history.execute('UPDATE thread_turns SET started_at=started_at+?, completed_at=completed_at+?', (base, base))
        self.zcode.execute('UPDATE turn_usage SET started_at=started_at+?,completed_at=completed_at+?', (base * 1000, base * 1000))
        self.history.commit(); self.zcode.commit()
        result = read_activity(base + 1000, self.root, now=base + 1200)
        self.assertEqual(result['codex']['completed'], 2)
        self.assertEqual(result['codex']['completedRounds'], 3)
        self.assertEqual(result['codex']['issues'], 1)  # failure + interruption of the same task
        self.assertEqual(result['codex']['lastCompletedAt'], base + 1150)
        self.assertEqual(result['zcode']['completed'], 1)
        self.assertEqual(result['zcode']['completedRounds'], 2)
        self.assertEqual(result['zcode']['issues'], 1)
        self.assertEqual(result['zcode']['lastCompletedAt'], base + 1020)
        encoded = json.dumps(result)
        for private in ('PRIVATE', 'thread_id', 'session_id', 'title', 'tasks'):
            self.assertNotIn(private, encoded)

    def test_unavailable_does_not_become_zero_and_history_survives_reader_restart(self):
        first = read_activity(1000, self.root, now=1200)
        second = read_activity(1000, self.root, now=1200)
        self.assertEqual(first['codex'], second['codex'])
        self.history.close()
        (self.root / '.codex/thread_history_1.sqlite').unlink()
        missing = read_activity(1000, self.root, now=1200)['codex']
        self.assertEqual(missing, {'available': False})

    def test_start_validation_and_bounded_versioned_cache(self):
        self.assertEqual(parse_since('1000.123', now=1200), 1000.123)
        for value in ('nan', 'inf', '-inf', '1400', '-9000000', 'invalid'):
            with self.assertRaises(ValueError):
                parse_since(value, now=1200)
        cache = ActivityCache()
        with patch('task_activity.read_activity', return_value={'codex': {'completed': 0}}) as reader:
            cache.get(1000, 'v1'); cache.get(1000, 'v1')
            self.assertEqual(reader.call_count, 1)
            cache.get(1000, 'v2')
            self.assertEqual(reader.call_count, 2)  # push changes invalidate the cache immediately
            for start in range(100):
                cache.get(start, 'v3')
            self.assertLessEqual(len(cache.entries), 32)


if __name__ == '__main__':
    unittest.main()
