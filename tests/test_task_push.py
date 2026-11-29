import copy
import threading
import unittest
from unittest.mock import patch

from server import TaskSnapshot
from task_status import board


def state(status='running', finished=None):
    task={'title':'Build','status':status,'updatedAt':1000}
    if finished is not None:task['finishedAt']=finished
    return {'codex':{'available':True,'counts':{status:1},'total':1,'tasks':[task]},
            'zcode':{'available':True,'counts':{},'total':0,'tasks':[]},'checkedAt':1000}


class TaskPushTests(unittest.TestCase):
    def test_completion_notifies_waiting_subscriber(self):
        cache=TaskSnapshot();cache.publish(state())
        version=cache.version();entered=threading.Event();received=[]
        original=cache.changed.wait_for
        def wait(predicate,timeout):
            entered.set();return original(predicate,timeout)
        with patch.object(cache.changed,'wait_for',side_effect=wait):
            worker=threading.Thread(target=lambda:received.append(cache.wait_change(version,2)))
            worker.start();self.assertTrue(entered.wait(1))
            cache.publish(state('completed',1100))
            worker.join(1)
        self.assertFalse(worker.is_alive());self.assertNotEqual(received,[version])

    def test_timestamps_do_not_push_but_another_completed_round_does(self):
        cache=TaskSnapshot();value=state('completed',1100)
        cache.publish(value);initial=cache.version()
        updated=copy.deepcopy(value);updated['checkedAt']=1200
        updated['codex']['tasks'][0]['updatedAt']=1200
        cache.publish(updated);self.assertEqual(cache.version(),initial)
        updated['codex']['tasks'][0]['finishedAt']=1200.001
        cache.publish(updated);self.assertNotEqual(cache.version(),initial)
        self.assertEqual(cache.wait_change(cache.version(),0),cache.version())

    def test_finished_marker_uses_actual_completion_not_poll_time(self):
        task=board([('Task','completed',2000,None,False,1795700000123)])['tasks'][0]
        self.assertEqual(task['finishedAt'],1795700000.123)
        self.assertNotIn('finishedAt',board([('Task','completed',2000)])['tasks'][0])
