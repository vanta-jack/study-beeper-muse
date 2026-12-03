"""Read-only Muse test client: cookies -> VM wake -> gateway token -> Noise XX -> GET /api/session/list.

Usage:
  python client/list_sessions.py --cookies ~/capture/secrets/cookies.json [--path /api/session/list]

Only GET requests are allowed. Prints session titles/ids; never prints cookies or tokens.
"""
import argparse, asyncio, json, os, sys

sys.path.insert(0, os.path.dirname(__file__))
from muse_http import MuseHTTP
from muse_noise import MuseNoise
import handshake_payloads as hp


def summarize(data):
    try:
        j = json.loads(data)
    except ValueError:
        return f"<{len(data)} bytes non-JSON>"
    sessions = (j.get("result") or {}).get("sessions") if isinstance(j, dict) else None
    if not isinstance(sessions, list):
        return json.dumps(j)[:800]
    lines = [f"{len(sessions)} session(s)"]
    for s in sessions:
        kind = "main" if s.get("is_primary") else "side chat"
        flags = ",".join(f for f in ("archived", "pinned") if s.get(f))
        lines.append(f"  - [{kind}] {s.get('title')!r} id={s.get('session_id')} unread={s.get('unread_count')} {flags}".rstrip())
    return "\n".join(lines)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookies", default=os.path.expanduser("~/capture/secrets/cookies.json"))
    ap.add_argument("--path", default="/api/session/list")
    ap.add_argument("--raw", action="store_true", help="print the full JSON body")
    a = ap.parse_args()

    http = MuseHTTP.from_file(a.cookies)
    print("auth/check:", http.auth_check())
    vm = http.discover_vm()
    print("vm: discovered")
    print("vm/wake:", http.wake(vm["vm_id"]))
    token, notary = http.gateway_token(vm["gateway_url"], vm["vm_name"])
    print(f"hatch/token: ok (token {len(token)}B, notary {'yes' if notary else 'no'})")

    nonce = hp.client_nonce()
    conn = await MuseNoise.connect(vm["vm_id"], token, notary, hp.message1_payload(nonce))
    info = hp.decode_message2_payload(conn.msg2_payload)
    print("msg2 payload:", info)
    try:
        status, headers, body = await conn.request("GET", a.path)
        print(f"GET {a.path} -> {status} ({headers.get('content-type')}, {len(body)}B)")
        print(body.decode("utf-8", "replace") if a.raw else summarize(body))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
