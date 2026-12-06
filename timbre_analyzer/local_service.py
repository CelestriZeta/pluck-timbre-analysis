"""Window-owned loopback service. No child Python process is started."""
from threading import Thread
from http.server import ThreadingHTTPServer
from server import Handler


class LocalService:
    def __init__(self, port=0):
        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        self.thread.start()
        self.closed = False

    def close(self):
        if not self.closed:
            self.closed = True
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=3)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
