"""Loopback-only app: static design, durable jobs, one RAG worker. No extra dependencies."""
import argparse
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from urllib.parse import unquote, urlsplit
import uuid

from .rag_adapter import ROOT, RagAdapter, RagError, envelope

FRONTEND = ROOT / 'libertad-estonia'


class Jobs:
    def __init__(self, path, adapter_factory=RagAdapter):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner TEXT, key TEXT, question TEXT, state TEXT, created REAL, code INTEGER, result TEXT, UNIQUE(owner,key))')
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.ready, self.failure = False, None
        self.adapter_factory = adapter_factory
        with self.db:
            # A lost response must never trigger another paid inference after restart.
            for (rid,) in self.db.execute("SELECT id FROM jobs WHERE state IN ('pending','active')").fetchall():
                self._finish(rid, 503, envelope(rid, 'error', error_code='REQUEST_INTERRUPTED'))

    def _finish(self, rid, code, result):
        self.db.execute("UPDATE jobs SET state='done',code=?,result=? WHERE id=?", (code, json.dumps(result, ensure_ascii=False), rid))

    def admit(self, owner, key, question):
        with self.lock, self.db:
            row = self.db.execute('SELECT id,question,code,result FROM jobs WHERE owner=? AND key=?', (owner, key)).fetchone()
            if row:
                if row[1] != question:
                    return 409, envelope(row[0], 'rejected', error_code='IDEMPOTENCY_CONFLICT')
                return (row[2], json.loads(row[3])) if row[3] else (202, envelope(row[0], 'pending'))
            rid = str(uuid.uuid4())
            if not self.ready:
                return 503, envelope(rid, 'error', error_code=self.failure or 'SERVICE_STARTING')
            if self.db.execute("SELECT count(*) FROM jobs WHERE state IN ('pending','active')").fetchone()[0] >= 5:
                return 503, envelope(rid, 'error', error_code='SERVICE_BUSY')
            self.db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)', (rid, owner, key, question, 'pending', time.time(), 202, None))
        self.wake.set()
        return 202, envelope(rid, 'pending')

    def get(self, owner, rid):
        with self.lock:
            row = self.db.execute('SELECT code,result FROM jobs WHERE owner=? AND id=?', (owner, rid)).fetchone()
        if row is None:
            return 404, envelope(rid, 'rejected', error_code='REQUEST_NOT_FOUND')
        return (row[0], json.loads(row[1])) if row[1] else (202, envelope(rid, 'pending'))

    def work(self):
        adapter = None
        try:
            adapter = self.adapter_factory()
            self.ready = True
            print('RAG listo. Consultas disponibles.', flush=True)
            while not self.stop.is_set():
                with self.lock, self.db:
                    row = self.db.execute("SELECT id,question,created FROM jobs WHERE state='pending' ORDER BY created LIMIT 1").fetchone()
                    if row:
                        self.db.execute("UPDATE jobs SET state='active' WHERE id=?", (row[0],))
                if not row:
                    self.wake.wait(1)
                    self.wake.clear()
                    continue
                rid, question, created = row
                try:
                    if time.time() - created > 180:
                        raise RagError('QUEUE_WAIT_EXPIRED')
                    result, code = adapter.ask(question, rid), 200
                except RagError as exc:
                    code, result = exc.http_status, envelope(rid, 'error', error_code=exc.code)
                except Exception as exc:
                    # Only the exception class is logged; no prompts or credentials.
                    print('Consulta fallida:', rid, type(exc).__name__, flush=True)
                    code, result = 500, envelope(rid, 'error', error_code='INTERNAL_ERROR')
                with self.lock, self.db:
                    self._finish(rid, code, result)
        except Exception as exc:
            self.failure = exc.code if isinstance(exc, RagError) else 'RAG_STARTUP_FAILED'
            print('Inicio RAG fallido:', self.failure, type(exc).__name__, flush=True)
        finally:
            self.ready = False
            if adapter:
                adapter.close()


def parse_question(raw):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError('duplicate')
            obj[key] = value
        return obj
    try:
        data = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise RagError('INVALID_JSON', 400) from None
    if (not isinstance(data, dict) or set(data) != {'question'} or not isinstance(data['question'], str)
            or not data['question'].strip() or not 1 <= len(data['question']) <= 2000
            or any(0xD800 <= ord(c) <= 0xDFFF for c in data['question'])):
        raise RagError('REQUEST_VALIDATION_ERROR', 422)
    return data['question']


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, fmt, *args):
        pass

    def allowed(self):
        host = self.headers.get('Host', '')
        allowed = {f'localhost:{self.server.server_port}', f'127.0.0.1:{self.server.server_port}'}
        origin = self.headers.get('Origin')
        origins = {'http://' + h for h in allowed}
        if getattr(self.server, 'public_origin', ''):
            origins.add(self.server.public_origin)
        return host in allowed and (not origin or origin in origins)

    def owner(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
            token = cookie['local_session'].value if 'local_session' in cookie else ''
        except Exception:
            token = ''
        if len(token) != 64 or any(c not in '0123456789abcdef' for c in token):
            token = secrets.token_hex(32)
            self.new_cookie = token
        return hashlib.sha256(token.encode()).hexdigest()

    def send_json(self, code, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if getattr(self, 'new_cookie', None):
            self.send_header('Set-Cookie', f'local_session={self.new_cookie}; HttpOnly; SameSite=Strict; Path=/' + ('; Secure' if getattr(self.server, 'public_origin', '') else ''))
        if code == 202:
            self.send_header('Location', '/api/requests/' + value['request_id'])
        if code in (202, 503):
            self.send_header('Retry-After', '3')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        rid = str(uuid.uuid4())
        try:
            if not self.allowed():
                raise RagError('REQUEST_FORBIDDEN', 403)
            if self.path != '/api/ask':
                raise RagError('REQUEST_NOT_FOUND', 404)
            owner = self.owner()
            if self.headers.get('Content-Type', '').split(';')[0].strip().lower() != 'application/json':
                raise RagError('UNSUPPORTED_MEDIA_TYPE', 415)
            try:
                size = int(self.headers.get('Content-Length', '-1'))
            except ValueError:
                raise RagError('INVALID_JSON', 400) from None
            if size > 16384:
                raise RagError('PAYLOAD_TOO_LARGE', 413)
            if size < 0 or self.headers.get('Transfer-Encoding'):
                raise RagError('INVALID_JSON', 400)
            question = parse_question(self.rfile.read(size))
            key = self.headers.get('Idempotency-Key', '')
            try:
                uuid.UUID(key)
            except ValueError:
                raise RagError('INVALID_IDEMPOTENCY_KEY', 422) from None
            code, value = self.server.jobs.admit(owner, key, question)
            self.send_json(code, value)
        except RagError as exc:
            self.send_json(exc.http_status, envelope(rid, 'rejected', error_code=exc.code))

    def do_GET(self):
        if not self.allowed():
            self.send_json(403, envelope(str(uuid.uuid4()), 'rejected', error_code='REQUEST_FORBIDDEN'))
            return
        owner = self.owner()
        path = unquote(urlsplit(self.path).path)
        if path == '/api/health':
            jobs = self.server.jobs
            self.send_json(200, {'ready': jobs.ready, 'status': 'ready' if jobs.ready else 'error' if jobs.failure else 'starting', 'error_code': jobs.failure})
            return
        if path.startswith('/api/requests/'):
            self.send_json(*self.server.jobs.get(owner, path.rsplit('/', 1)[-1]))
            return
        if path == '/documents/PlanEstonia.pdf':
            target = ROOT / 'documents/PlanEstonia.pdf'
        elif path in ('/', '/index.html', '/app.js', '/config.js', '/styles.css'):
            target = FRONTEND / ('index.html' if path == '/' else path[1:])
        elif path.startswith('/assets/'):
            target = (FRONTEND / path[1:]).resolve()
            if not target.is_relative_to((FRONTEND / 'assets').resolve()):
                self.send_error(404)
                return
        else:
            self.send_error(404)
            return
        if not target.is_file():
            self.send_error(404)
            return
        self.send_response(200)
        mime = mimetypes.guess_type(str(target))[0] or 'application/octet-stream'
        self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith('text/') or mime == 'application/javascript' else ''))
        self.send_header('Content-Length', str(target.stat().st_size))
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if getattr(self, 'new_cookie', None):
            self.send_header('Set-Cookie', f'local_session={self.new_cookie}; HttpOnly; SameSite=Strict; Path=/' + ('; Secure' if getattr(self.server, 'public_origin', '') else ''))
        self.end_headers()
        try:
            with target.open('rb') as source:
                while block := source.read(65536):
                    self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description='Plan Estonia local: frontend y RAG en un puerto')
    parser.add_argument('--port', type=int, default=4173)
    args = parser.parse_args()
    runtime = ROOT / 'tmp/local-app'
    runtime.mkdir(parents=True, exist_ok=True)
    # Guard the singleton even if someone starts another port against the same ledger.
    lockfile = (runtime / 'server.lock').open('a+b')
    lockfile.seek(0)
    if not lockfile.read(1):
        lockfile.write(b'0')
        lockfile.flush()
    lockfile.seek(0)
    try:
        if __import__('os').name == 'nt':
            import msvcrt
            msvcrt.locking(lockfile.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit('Ya hay un servidor local usando este runtime.') from None
    # Bind before loading models: a second launch cannot race the RAG globals.
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    public_origin = os.environ.get('PUBLIC_ORIGIN', '').rstrip('/')
    if public_origin:
        parsed = urlsplit(public_origin)
        if parsed.scheme != 'https' or not parsed.netloc or parsed.path or parsed.query or parsed.fragment or parsed.username:
            raise SystemExit('PUBLIC_ORIGIN debe ser un origen HTTPS sin ruta.')
    server.public_origin = public_origin
    server.jobs = Jobs(ROOT / 'tmp/local-app/jobs.sqlite3')
    worker = threading.Thread(target=server.jobs.work, name='rag-worker', daemon=True)
    worker.start()
    print(f'Plan Estonia: http://localhost:{args.port} (cargando RAG)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.jobs.stop.set()
        server.jobs.wake.set()
        server.server_close()
        worker.join()
        lockfile.close()


if __name__ == '__main__':
    main()
