import socket
import sys
import unittest
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_service import LocalService


class LocalServiceTests(unittest.TestCase):
    def test_context_shutdown_releases_listener_and_thread(self):
        opener = build_opener(ProxyHandler({}))
        with LocalService() as service:
            port = service.server.server_port
            with opener.open(service.url+'/api/health', timeout=5) as response:
                self.assertEqual(response.status, 200)
        self.assertFalse(service.thread.is_alive())
        with socket.socket() as probe:
            self.assertNotEqual(probe.connect_ex(('127.0.0.1', port)), 0)
        service.close()  # Both closeEvent and aboutToQuit may call close.
