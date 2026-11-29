import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import task_status as tasks


class TaskTimingTests(unittest.TestCase):
    def test_exact_start_is_not_updated_time(self):
        with patch.object(tasks.time, 'time', return_value=2000):
            task = tasks.board([('Task', 'running', 1990, 1500)])['tasks'][0]
        self.assertEqual(task['startedAt'], 1500)
        self.assertFalse(task['durationApproximate'])
        self.assertEqual(task['updatedAt'], 1990)

    def test_missing_start_is_unknown(self):
        with patch.object(tasks.time, 'time', return_value=2000):
            task = tasks.board([('Task', 'running', 1990)])['tasks'][0]
        self.assertIsNone(task['startedAt'])

    def test_zcode_observation_tracks_status_and_resets_after_gap(self):
        tasks._zcode_observed.clear()
        tasks._zcode_last_poll = 0
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            connection = sqlite3.connect(root / 'tasks-index.sqlite')
            connection.execute('CREATE TABLE tasks(title,task_status,updated_at,workspace_key,task_id,archived,deleted)')
            connection.execute("INSERT INTO tasks VALUES('Task','running',1990,'w','t',0,0)")
            connection.commit()
            def read(at):
                with patch.object(tasks.time, 'time', return_value=at):
                    return tasks.zcode_tasks(root)['tasks'][0]
            self.assertEqual(read(2000)['startedAt'], 2000)
            self.assertEqual(read(2010)['startedAt'], 2000)
            self.assertTrue(read(2020)['durationApproximate'])
            connection.execute("UPDATE tasks SET task_status='completed'")
            connection.commit()
            self.assertNotIn('startedAt', read(2030))
            connection.execute("UPDATE tasks SET task_status='running',updated_at=2035")
            connection.commit()
            self.assertEqual(read(2040)['startedAt'], 2040)
            self.assertEqual(read(2100)['startedAt'], 2100)
            connection.close()


if __name__ == '__main__':
    unittest.main()
