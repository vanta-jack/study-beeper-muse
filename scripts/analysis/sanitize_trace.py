"""Sanitize a cdplog.py JSONL capture so it can be committed.

Drops header/cookie/token values, redacts secrets in URLs and bodies, and
summarizes encrypted WebSocket frames as direction + length + first bytes.
Usage: python sanitize_trace.py raw.jsonl out.jsonl
"""
import ast, json, re, sys, urllib.parse as up

SECRET_KEYS = re.compile(r'(token|auth|cookie|sess|secret|password|otp|code|nonce|key|signature|binding|frl_|hatch_)', re.I)
IPV4 = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)
LONG = re.compile(r'[A-Za-z0-9_\-+/=.]{32,}')
EMAIL = re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+')
SKIP = ('.js', '.css', '.woff', '.png', '.webp', '.svg', '.mp4', '.jpg', '.ico', 'blob:')

def scrub(s):
    if not s:
        return s
    s = EMAIL.sub('<email>', s)
    s = IPV4.sub('<ip>', s)
    s = UUID.sub('<uuid>', s)
    s = re.sub(r'("?(?:otp_code|contact_point|frl_access_token|access_token|token|notary_token|session_binding_id|viewer_id|account_id|user_id|fbid)"?\\?"?\s*[:=]\s*\\?"?)[^"&,}\s]+', r'\1<redacted>', s)
    return LONG.sub(lambda m: f'<{len(m.group(0))}b>', s)

def url(u):
    p = up.urlparse(u)
    q = [(k, '<redacted>' if SECRET_KEYS.search(k) or k in ('vm_id', 'request_id') else v) for k, v in up.parse_qsl(p.query)]
    return up.urlunparse(p._replace(path=UUID.sub('<uuid>', p.path), query=up.urlencode(q)))

def headers(h):
    return {k: ('<redacted>' if SECRET_KEYS.search(k) else scrub(v)) for k, v in (h or {}).items()}

def main(src, dst):
    out = open(dst, 'w')
    for line in open(src):
        e = json.loads(line)
        k = e['kind']
        if k == 'http':
            if any(x in e['url'] for x in SKIP) or 'facebook' in e['url'] or 'falco' in e['url'] or 'client-ip' in e['url']:
                continue
            e = dict(kind=k, t=e['t'], method=e['method'], url=url(e['url']), status=e['status'],
                     req_headers=headers(e.get('req_headers')), resp_headers=headers(e.get('resp_headers')),
                     post=scrub(e.get('post')), body=scrub((e.get('body') or '')[:4000]))
        elif k in ('ws_sent', 'ws_recv'):
            d = e['data']
            try:
                b, trunc = (ast.literal_eval(d) if d.startswith(("b'", 'b"')) else d.encode()), False
            except (SyntaxError, ValueError):
                b, trunc = b'', True  # logger truncated frame repr at 20000 chars
            e = dict(kind=k, t=e['t'], url=url(e['url']), length=len(b) if not trunc else None,
                     truncated=trunc, head=b[:4].hex())
        elif k == 'ws_open':
            e = dict(kind=k, t=e['t'], url=url(e['url']))
        else:
            e = dict(kind=k, t=e.get('t'))
        out.write(json.dumps(e) + '\n')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
