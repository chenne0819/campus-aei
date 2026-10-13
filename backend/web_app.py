"""Local teaching/demo UI over the existing restricted database API.

Run from the project root: python -m backend.web_app --config demo_config.json
Profile switching is a local demonstration control, not production login.
"""
import argparse
from datetime import datetime
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import psycopg
from . import app

FRONTEND_DIR = Path(__file__).resolve().parents[1] / 'frontend'
READS = {'browse','mine','allowance','outcomes','context'}
FIELDS = {
    'browse': (), 'mine': (), 'outcomes': (), 'context': (), 'allowance': ('day',),
    'reserve': ('batch','quantity'), 'cancel': ('reservation',),
    'collect': ('reservation','amount','method'), 'close': ('batch',),
    'withdraw': ('batch',), 'dispose': ('batch','quantity','method'),
    'publish': ('source','location','title','portions','price','reference','start','end','safe','notes'),
}
POSITIONAL = {'allowance':('day',), 'reserve':('batch','quantity'),
              'cancel':('reservation',), 'collect':('reservation',),
              'close':('batch',), 'withdraw':('batch',),
              'dispose':('batch','quantity','method')}


class FormArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # Request-local errors: never redirect process-wide stderr in a thread.
        raise ValueError(message)


def arguments(payload):
    command = payload.get('command')
    if command not in FIELDS:
        raise ValueError('Choose a supported operation.')
    fields = payload.get('fields', {})
    if not isinstance(fields, dict) or set(fields) - set(FIELDS[command]):
        raise ValueError('Unexpected form fields.')
    argv = [command]
    for key in POSITIONAL.get(command, ()):
        value = fields.get(key)
        if not isinstance(value, str) or not value or value.startswith('-'):
            raise ValueError('Enter a valid '+key+'.')
        argv.append(value)
    for key in FIELDS[command]:
        if key in POSITIONAL.get(command, ()):
            continue
        value = fields.get(key)
        if value in (None, ''):
            continue
        if not isinstance(value, str):
            raise ValueError('Form values must be text.')
        argv.append('--'+key+'='+value)
    return app.build_parser(parser_class=FormArgumentParser).parse_args(argv)


def run_operation(config, payload):
    profile = payload.get('profile')
    if profile not in config['profiles']:
        raise ValueError('Choose a configured demonstration profile.')
    args = arguments(payload)
    options = dict(config['connection'], **config['profiles'][profile])
    with psycopg.connect(**options, autocommit=True, application_name='campus_surplus_web', connect_timeout=5) as conn:
        conn.execute("SET TIME ZONE 'Australia/Sydney'")
        conn.execute("SET default_transaction_isolation TO 'read committed'")
        conn.execute("SET statement_timeout TO '15s'")
        return app.execute(conn, args)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, port, config):
        super().__init__(('127.0.0.1', port), Handler)
        self.config = config
        self.token = secrets.token_urlsafe(32)
        self.origin = 'http://127.0.0.1:'+str(self.server_port)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        # Bound stalled local requests instead of holding a worker indefinitely.
        self.connection.settimeout(5)

    def log_message(self, *args):
        pass  # Do not write form values or connection information to access logs.

    def send(self, status, data, content_type='application/json; charset=utf-8'):
        body = json.dumps(data, default=str).encode() if not isinstance(data, bytes) else data
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get_all('Host') == ['127.0.0.1:'+str(self.server.server_port)]

    def do_GET(self):
        if not self.valid_host():
            return self.send(403, {'error':'Use the local application address.'})
        try:
            target = urlsplit(self.path)
            if target.scheme or target.netloc:
                raise ValueError('Use a local path.')
            path = target.path
        except ValueError:
            return self.send(400, {'error':'Invalid local request path.'})
        if path == '/api/bootstrap':
            now = datetime.now(ZoneInfo('Australia/Sydney'))
            return self.send(200, {'profiles':list(self.server.config['profiles']), 'token':self.server.token,
                                   'today':now.date().isoformat()})
        paths = {'/':('index.html','text/html'), '/style.css':('style.css','text/css'), '/ui.js':('ui.js','text/javascript'), '/format.js':('format.js','text/javascript'), '/presentation.js':('presentation.js','text/javascript')}
        assets = {'/assets/shared-table.webp':'image/webp','/assets/preparation.webp':'image/webp','/assets/collection.webp':'image/webp','/assets/icons.svg':'image/svg+xml'}
        if path in assets:
            return self.send(200,(FRONTEND_DIR/path.lstrip('/')).read_bytes(),assets[path])
        if path not in paths:
            return self.send(404, {'error':'Page not found.'})
        name, mime = paths[path]
        self.send(200,(FRONTEND_DIR/name).read_bytes(),mime+'; charset=utf-8')

    def do_POST(self):
        tokens = self.headers.get_all('X-CSF-Token', [])
        token_valid = (len(tokens) == 1 and tokens[0].isascii()
                       and secrets.compare_digest(tokens[0], self.server.token))
        if not self.valid_host() or self.headers.get_all('Origin') != [self.server.origin] or not token_valid:
            return self.send(403, {'error':'Reload the local app before submitting.'})
        if self.path != '/api/action':
            return self.send(404, {'error':'Operation not found.'})
        try:
            if self.headers.get('Transfer-Encoding') is not None or len(self.headers.get_all('Content-Length', [])) != 1:
                return self.send(400, {'error':'Send one length-delimited JSON form.'})
            size = int(self.headers.get('Content-Length','0'))
            if not 0 < size <= 16000 or self.headers.get_content_type() != 'application/json':
                return self.send(400, {'error':'Send a small JSON form.'})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload,dict) or set(payload)-{'profile','command','fields'}:
                raise ValueError('Invalid request.')
            rows = run_operation(self.server.config,payload)
            self.send(200, {'rows':rows, 'committed':payload['command'] not in READS})
        except (RecursionError, TimeoutError):
            self.send(400, {'error':'Incomplete or excessively nested JSON form.'})
        except (ValueError, KeyError, TypeError) as exc:
            self.send(400, {'error':str(exc)})
        except psycopg.Error as exc:
            ambiguous = not exc.sqlstate or exc.sqlstate.startswith('08') or exc.sqlstate in ('57P01','57P02','57P03')
            message = ('Connection interrupted. The result may be unknown. Refresh your reservations before retrying.' if ambiguous else exc.diag.message_primary or 'The database rejected this operation.')
            self.send(503 if ambiguous else 409, {'error':message, 'code':exc.sqlstate, 'outcome':'UNKNOWN' if ambiguous else 'ROLLED_BACK'})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--port',type=int,default=8765)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    server = Server(args.port,config)
    print('Campus Aei: '+server.origin,flush=True)
    print('Local demonstration profiles only. Press Ctrl+C to stop.',flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
