import socket
import threading
import time
import unittest
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler

from server import BoundedHTTPServer, TaskSnapshot, stream_task_changes


class ServerLimitTests(unittest.TestCase):
    def setUp(self):
        tasks=TaskSnapshot()
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path=='/events':
                    stream_task_changes(self,tasks,check_interval=.02,heartbeat=.1)
                else:
                    self.send_response(200);self.end_headers();self.wfile.write(b'ok')
            def log_message(self,*args):pass
        self.server=BoundedHTTPServer(('127.0.0.1',0),Handler,max_workers=3,max_streams=1,request_timeout=.15)
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.01},daemon=True)
        self.thread.start();self.base='http://127.0.0.1:'+str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join(1)

    def wait_for(self,predicate):
        deadline=time.monotonic()+1
        while not predicate() and time.monotonic()<deadline:time.sleep(.005)
        self.assertTrue(predicate())

    def test_stream_limit_does_not_block_api_and_disconnect_releases_slot(self):
        first=urllib.request.urlopen(self.base+'/events',timeout=1)
        self.addCleanup(first.close)
        self.assertEqual(first.readline().strip(),b'event: tasks')
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(self.base+'/events',timeout=1)
        self.assertEqual(error.exception.code,429)
        error.exception.close()
        with urllib.request.urlopen(self.base+'/api',timeout=1) as response:
            self.assertEqual(response.read(),b'ok')
        first.close()
        self.wait_for(lambda:not self.server.diagnostics()['activePushClients'])
        with urllib.request.urlopen(self.base+'/events',timeout=1) as response:
            self.assertEqual(response.status,200)

    def test_worker_bound_and_slow_header_timeout(self):
        sockets=[]
        self.addCleanup(lambda:[connection.close() for connection in sockets])
        for _ in range(3):
            connection=socket.create_connection(self.server.server_address,timeout=1)
            connection.sendall(b'GET /api HTTP/1.1\r\nX-Slow: ')
            sockets.append(connection)
        self.wait_for(lambda:self.server.worker_slots._value==0)
        extra=socket.create_connection(self.server.server_address,timeout=1)
        try:
            try:self.assertEqual(extra.recv(1),b'')
            except ConnectionResetError:pass
        finally:extra.close()
        self.wait_for(lambda:self.server.worker_slots._value==3)
        with urllib.request.urlopen(self.base+'/api',timeout=1) as response:
            self.assertEqual(response.read(),b'ok')


if __name__=='__main__':unittest.main()
