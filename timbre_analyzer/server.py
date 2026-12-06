"""Loopback-only, dependency-light local audio analyzer. No uploaded audio is saved."""
import argparse
import json
import mimetypes
import random
import sys
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
from threading import BoundedSemaphore, Timer
import webbrowser
from engine.analyzer import analyze_audio, REFERENCE

APP = Path(__file__).resolve().parent
EXAMPLES = json.loads((APP/'research/examples.json').read_text(encoding='utf-8'))
LOCK = BoundedSemaphore(1)


class Handler(BaseHTTPRequestHandler):
    server_version = 'TimbreLocal/1.0'

    def send_bytes(self, body, content_type, status=200, headers=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def send_json(self, obj, status=200):
        self.send_bytes(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode('utf-8'), 'application/json; charset=utf-8', status)

    def do_GET(self):
        route = urlparse(self.path).path
        if route == '/api/health':
            self.send_json({'app': 'timbre_analyzer', 'ready': True, 'example_count': len(EXAMPLES),
                            'packaged': bool(getattr(sys, 'frozen', False))}); return
        if route == '/api/reference':
            self.send_json({k: v for k, v in REFERENCE.items() if k != 'features'}); return
        if route == '/api/example':
            excluded = parse_qs(urlparse(self.path).query).get('exclude', [''])[0]
            candidates = [e for e in EXAMPLES if e['sample_id'] != excluded] or EXAMPLES
            example = random.choice(candidates)
            self.send_bytes((APP/'research'/example['file']).read_bytes(), 'audio/wav', headers={
                'X-Example-Id': example['sample_id'], 'X-Example-Name': quote(example['name'])})
            return
        public = {'/': 'index.html', '/app.js': 'app.js', '/style.css': 'style.css', '/favicon.svg': 'favicon.svg'}
        if route not in public:
            self.send_json({'error': '找不到页面。'}, 404); return
        path = APP/'static'/public[route]
        if not path.is_file():
            self.send_json({'error': '界面文件缺失。'}, 404); return
        mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        self.send_bytes(path.read_bytes(), mime+'; charset=utf-8')

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != '/api/analyze':
            self.send_json({'error': '找不到接口。'}, 404); return
        origin = self.headers.get('Origin')
        allowed = {f'http://127.0.0.1:{self.server.server_port}', f'http://localhost:{self.server.server_port}'}
        if origin and origin not in allowed:
            self.send_json({'error': '请从本机分析器页面提交音频。'}, 403); return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 48*1024**2:
                self.send_json({'error': '请选择不超过48 MB的音频文件。'}, 413); return
            query = parse_qs(parsed.query)
            start = float(query.get('start', ['0'])[0])
            end = float(query['end'][0]) if 'end' in query else None
            onset = float(query['onset'][0]) if 'onset' in query else None
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise ValueError('文件传输不完整，请重新选择。')
            with LOCK:
                response = analyze_audio(payload, start, end, onset)
            self.send_json(response)
        except ValueError as exc:
            self.send_json({'error': str(exc)}, 400)
        except Exception:
            self.send_json({'error': '分析未完成。请尝试单次发声的PCM WAV文件，并检查所选片段。'}, 500)

    def log_message(self, fmt, *args):
        print(f'{self.address_string()} {fmt % args}', flush=True)


def main():
    parser = argparse.ArgumentParser(description='三种主观音色的本地音频分析器')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    server = None
    for port in range(args.port, args.port+10):
        try:
            server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit('无法启动本机服务，请尝试 --port 其他端口。')
    url = f'http://127.0.0.1:{server.server_port}'
    print(f'三维音色分析器已启动：{url}\n请保持此窗口打开。按 Ctrl+C 退出。', flush=True)
    if not args.no_browser:
        Timer(.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
