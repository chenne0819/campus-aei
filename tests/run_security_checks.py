"""HTTP boundary checks on an ephemeral loopback server. No database writes."""
from datetime import datetime, timezone
from pathlib import Path
from http.client import HTTPConnection
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.web_app import Server

server = Server(0, {'profiles': {'claimant': {}}, 'connection': {}})
threading.Thread(target=server.serve_forever, daemon=True).start()
results = []
status = 'FAIL'

def request(body=b'{}', extra=(), path='/api/action', replace=()):
    conn = HTTPConnection('127.0.0.1', server.server_port, timeout=8)
    headers = [('Host', f'127.0.0.1:{server.server_port}'),
               ('Origin', server.origin), ('X-CSF-Token', server.token),
               ('Content-Type', 'application/json'), ('Content-Length', str(len(body)))]
    conn.putrequest('POST', path, skip_host=True)
    for key, value in [h for h in headers if h[0] not in replace] + list(extra):
        conn.putheader(key, value)
    conn.endheaders(body)
    response = conn.getresponse()
    answer = (response.status, response.read(), dict(response.getheaders()))
    conn.close()
    return answer

def check(name, expected, **kwargs):
    code, body, headers = request(**kwargs)
    assert code == expected, (name, code, body)
    assert 'Traceback' not in body.decode('utf-8')
    assert headers.get('Cache-Control') == 'no-store'
    results.append({'test': name, 'result': 'PASS'})

try:
    check('Non-ASCII token is rejected without disconnect', 403,
          extra=[('X-CSF-Token', '\xe9')], replace=['X-CSF-Token'])
    check('Duplicate token rejected', 403, extra=[('X-CSF-Token', server.token)])
    check('Duplicate Host rejected', 403, extra=[('Host', f'127.0.0.1:{server.server_port}')])
    check('Duplicate Origin rejected', 403, extra=[('Origin', server.origin)])
    check('Duplicate length rejected', 400, extra=[('Content-Length', '2')])
    check('Transfer encoding rejected', 400, extra=[('Transfer-Encoding', 'chunked')])
    check('Missing length rejected', 400, replace=['Content-Length'])
    check('Negative length rejected', 400, extra=[('Content-Length', '-1')], replace=['Content-Length'])
    check('Oversized body rejected', 400, body=b' ' * 16001)
    check('Non-JSON content type rejected', 400, extra=[('Content-Type', 'text/plain')], replace=['Content-Type'])
    check('Malformed JSON rejected', 400, body=b'{')
    check('Excessive nesting rejected without disconnect', 400, body=b'[' * 1100 + b']' * 1100)
    check('Top-level array rejected', 400, body=b'[]')
    check('Unexpected top-level identity rejected', 400, body=b'{"user_id":10}')
    check('Unknown endpoint rejected', 404, path='/api/admin')
    check('Stalled incomplete body is bounded', 400, body=b'{',
          extra=[('Content-Length', '2')], replace=['Content-Length'])
    for name, path in [('Malformed URL rejected without disconnect', 'http://[invalid/'),
                       ('Absolute URL target rejected', 'http://example.test/')]:
        conn = HTTPConnection('127.0.0.1', server.server_port, timeout=8)
        conn.request('GET', path, headers={'Host': f'127.0.0.1:{server.server_port}'})
        response = conn.getresponse()
        assert response.status == 400, (name, response.status)
        assert json.loads(response.read()) == {'error': 'Invalid local request path.'}
        conn.close()
        results.append({'test': name, 'result': 'PASS'})
    original_stderr = sys.stderr
    def invalid_form(index):
        marker = f'bad-{index}'
        payload = {'profile': 'claimant', 'command': 'reserve',
                   'fields': {'batch': marker, 'quantity': '1'}}
        code, body, _ = request(body=json.dumps(payload).encode())
        assert code == 400 and repr(marker) in json.loads(body)['error'], (index, code, body)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(invalid_form, range(32)))
    assert sys.stderr is original_stderr
    results.append({'test': '32 concurrent invalid forms keep their own errors and process stderr', 'result': 'PASS'})
    status = 'PASS'
finally:
    server.shutdown()
    server.server_close()
    files = [ROOT/'backend/web_app.py', Path(__file__)]
    report = {'status': status, 'generated_at_utc': datetime.now(timezone.utc).isoformat(),
              'passed': len(results), 'scope': 'Loopback HTTP parsing, request origin and malformed input. Separate from role/workflow tests.',
              'results': results, 'sha256': {str(p.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    Path(__file__).with_name('Security_Check_Results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps({'status': status, 'passed': len(results)}))
