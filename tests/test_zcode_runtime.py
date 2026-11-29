import datetime
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import task_status as tasks


BASE = 1794750000


class ZCodeRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.index = self.root / 'v2'
        self.cli = self.root / 'cli'
        self.index.mkdir()
        (self.cli / 'db').mkdir(parents=True)
        (self.cli / 'log').mkdir()
        self.log = self.cli / 'log/zcode-2026-11-15.jsonl'
        self.idx = sqlite3.connect(self.index / 'tasks-index.sqlite')
        self.addCleanup(self.idx.close)
        self.idx.execute('CREATE TABLE tasks(title,task_status,updated_at,workspace_key,task_id,archived,deleted)')
        self.idx.execute("INSERT INTO tasks VALUES('Custom title','completed',1000,'w','root',0,0)")
        self.idx.commit()
        self.db = sqlite3.connect(self.cli / 'db/db.sqlite')
        self.addCleanup(self.db.close)
        self.db.executescript('''
          CREATE TABLE session(id,title,parent_id,time_archived,time_deleted,time_updated,last_outcome);
          CREATE TABLE turn_usage(session_id,turn_id,status,started_at,completed_at);
          CREATE TABLE session_runtime_presence(session_id,process_id);
          INSERT INTO session VALUES('root','CLI title',NULL,NULL,NULL,1000000,'completed');
          INSERT INTO turn_usage VALUES('root','old','completed',900000,1000000);
          INSERT INTO session_runtime_presence VALUES('root',123);
        ''')
        self.db.execute('UPDATE turn_usage SET started_at=?,completed_at=?', ((BASE + 900)*1000, (BASE + 1000)*1000))
        self.db.commit()
        tasks._zcode_lifecycle = tasks.ZCodeLifecycle()
        tasks._zcode_observed.clear()
        tasks._zcode_last_poll = 0

    def event(self, event, stamp, session='root', newline=True):
        data = {'event': event, 'timestamp': datetime.datetime.fromtimestamp(
            BASE + stamp, datetime.timezone.utc).isoformat(), 'sessionId': session,
            'message': 'NEVER RETURN THIS', 'context': {'input': 'private prompt'}}
        with self.log.open('a') as output:
            output.write(json.dumps(data) + ('\n' if newline else ''))

    def read(self, alive=True):
        with patch.object(tasks.time, 'time', return_value=BASE + 2000), \
             patch.object(tasks, 'process_alive', return_value=alive):
            return tasks.zcode_tasks(self.index)

    def test_start_overrides_completed_index_and_old_finished_turn(self):
        self.event('turn.started', 1900)
        task = self.read()['tasks'][0]
        self.assertEqual(task['title'], 'Custom title')
        self.assertEqual(task['status'], 'running')
        self.assertEqual(task['startedAt'], BASE + 1900)
        self.assertFalse(task['durationApproximate'])
        self.assertNotIn('private', json.dumps(tasks._zcode_lifecycle.latest))
        # The collector incrementally sees completion despite the index remaining unchanged.
        self.event('turn.completed', 1990)
        self.assertEqual(self.read()['tasks'][0]['status'], 'completed')

    def test_open_idle_process_is_not_running_and_dead_turn_is_interrupted(self):
        self.assertEqual(self.read()['tasks'][0]['status'], 'completed')
        self.event('turn.started', 1900)
        self.assertEqual(self.read(alive=False)['tasks'][0]['status'], 'interrupted')

    def test_imported_task_without_runtime_history_keeps_index_status(self):
        self.db.execute('DELETE FROM turn_usage')
        self.db.execute('UPDATE session SET last_outcome=NULL')
        self.db.commit()
        self.assertEqual(self.read()['tasks'][0]['status'], 'completed')

    def test_partial_log_line_is_retried_and_terminal_failure_clears_run(self):
        self.event('turn.started', 1900, newline=False)
        self.assertEqual(self.read()['tasks'][0]['status'], 'completed')
        with self.log.open('a') as output:
            output.write('\n')
        self.assertEqual(self.read()['tasks'][0]['status'], 'running')
        self.event('turn.failed', 1990)
        self.assertEqual(self.read()['tasks'][0]['status'], 'failed')

    def test_database_completion_wins_over_older_start_event(self):
        self.event('turn.started', 1900)
        self.db.execute("INSERT INTO turn_usage VALUES('root','new','completed',1900000,1990000)")
        self.db.commit()
        self.db.execute("UPDATE turn_usage SET started_at=?,completed_at=? WHERE turn_id='new'",
                        ((BASE + 1900)*1000, (BASE + 1990)*1000))
        self.db.commit()
        self.assertEqual(self.read()['tasks'][0]['status'], 'completed')

    def test_hidden_and_child_sessions_excluded_new_root_session_included(self):
        self.idx.execute("UPDATE tasks SET archived=1")
        self.idx.commit()
        self.db.executescript('''
          INSERT INTO session VALUES('child','Child','root',NULL,NULL,1900000,NULL);
          INSERT INTO session VALUES('new','New root',NULL,NULL,NULL,1900000,NULL);
          INSERT INTO session_runtime_presence VALUES('child',123);
          INSERT INTO session_runtime_presence VALUES('new',123);
        ''')
        self.event('turn.started', 1900, 'child')
        self.event('turn.started', 1900, 'new')
        board = self.read()
        self.assertEqual(board['total'], 1)
        self.assertEqual(board['tasks'][0]['title'], 'New root')
        self.assertEqual(board['tasks'][0]['status'], 'running')


if __name__ == '__main__':
    unittest.main()
