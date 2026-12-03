#!/usr/bin/env python3
"""Re-run the known Muse/Beeper workflow and report pass/fail per stage.

Assumes the protocol in docs/2026-12-03-study/protocol-baseline.json is unchanged. Read-only:
the only Noise request is GET /api/session/list. Never prints cookies or tokens.

Usage:
  python .agents/skills/muse-beeper-verify/scripts/verify.py \
      [--cookies PATH] [--beeper-token-file PATH] [--offline] [--report report.json]

Accounts and paths default to the repo-root .env (see .env.example): MUSE_EMAIL, BEEPER_EMAIL,
MUSE_COOKIES, BEEPER_TOKEN_FILE.
Exit code: 0 all run stages passed, 1 a stage failed, 2 setup problem (missing deps/cookies).
"""
import argparse, asyncio, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "client"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from env_config import load_env, path_of  # noqa: E402

CFG = load_env()
BASELINE = json.load(open(os.path.join(ROOT, "docs", "2026-12-03-study", "protocol-baseline.json")))

results = []


def record(stage, ok, detail="", skipped=False):
    status = "skip" if skipped else ("pass" if ok else "fail")
    results.append({"stage": stage, "status": status, "detail": detail})
    print(f"[{status.upper():4}] {stage}" + (f": {detail}" if detail else ""), flush=True)
    return ok


def offline_stages():
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT,
                       capture_output=True, text=True)
    record("offline.unittests", r.returncode == 0, (r.stderr.strip().splitlines() or [""])[-1])

    import envelope, muse_noise, muse_http
    f = BASELINE["framing"]
    record("offline.framing_constants",
           envelope.MAX_CHUNK == f["max_chunk"] and envelope.SERVICES == f["services"],
           f"max_chunk={envelope.MAX_CHUNK}")
    g, h = BASELINE["gateway"], BASELINE["http"]
    record("offline.client_matches_baseline",
           muse_noise.GATEWAY_WS == g["ws"] and muse_noise.APP_ID == g["app_id"]
           and muse_noise.APP_VERSION == g["app_version"] and muse_http.BASE == h["base"],
           "gateway URL, app id/version, base URL")
    import noise
    record("offline.noise_protocol", noise.PROTOCOL.decode() == BASELINE["noise"]["protocol"],
           noise.PROTOCOL.decode())


async def live_stages(cookies_path):
    import handshake_payloads as hp
    from muse_http import MuseHTTP
    from muse_noise import MuseNoise

    if not os.path.exists(cookies_path):
        record("live.cookies", False, f"{cookies_path} not found; export with scripts/capture/dumpcookies.py")
        return False
    names = {c["name"] for c in json.load(open(cookies_path))}
    if not record("live.cookies", BASELINE["http"]["session_cookie"] in names,
                  f"{BASELINE['http']['session_cookie']} present={BASELINE['http']['session_cookie'] in names}"):
        return False

    http = MuseHTTP.from_file(cookies_path)
    try:
        a = http.auth_check()
    except Exception as e:  # urllib raises on 4xx/5xx
        record("live.auth_check", False, f"{type(e).__name__}: {e}")
        return False
    if not record("live.auth_check", a["status"] == 200 and a["ok"], f"status={a['status']} outcome={a['outcome']}"):
        return False
    try:
        vm = http.discover_vm()
        record("live.discover_vm", vm["gateway_url"].startswith("wss://"), "vmId/vmName/gatewayUrl found")
        st, wake = http.wake(vm["vm_id"])
        record("live.vm_wake", st == 200, f"status={st} result={wake}")
        token, notary = http.gateway_token(vm["gateway_url"], vm["vm_name"])
        record("live.gateway_token", bool(token), f"token={len(token)}B notary={'yes' if notary else 'no'}")
    except Exception as e:
        record("live.http_setup", False, f"{type(e).__name__}: {e}")
        return False

    conn = None
    for attempt in range(3):  # a just-woken VM can refuse the first connection
        try:
            conn = await MuseNoise.connect(vm["vm_id"], token, notary, hp.message1_payload(hp.client_nonce()),
                                           log=lambda *_: None)
            break
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            time.sleep(3)
    if not record("live.noise_handshake", conn is not None, "msg1/msg2/msg3/split" if conn else err):
        return False
    try:
        info = hp.decode_message2_payload(conn.msg2_payload)
        record("live.msg2_payload", info["kind"] == "standard",
               f"kind={info['kind']}" + ("" if info["kind"] == "standard" else " (RV challenge path is not implemented)"))
        if info["kind"] != "standard":
            record("live.session_list", True, "skipped: RV challenge handshake is not implemented", skipped=True)
            return True
        route = BASELINE["routes"]["sessions.list"]
        status, rh, body = await conn.request(route["httpMethod"], route["path"], service=route["service"])
        j = json.loads(body)
        sessions = (j.get("result") or {}).get("sessions") or []
        shape = BASELINE["session_list_response"]
        missing = sorted({k for s in sessions for k in shape["session_fields"] if k not in s}
                         | {k for k in shape["envelope"] if k not in j})
        primaries = sum(1 for s in sessions if s.get("is_primary"))
        record("live.session_list", status == 200 and not missing and primaries == 1,
               f"status={status} sessions={len(sessions)} main={primaries} side={len(sessions) - primaries}"
               + (f" missing_fields={missing}" if missing else ""))
    except Exception as e:
        record("live.session_list", False, f"{type(e).__name__}: {e}")
    finally:
        await conn.close()
    return True


def beeper_stage(token_file):
    """Ask Beeper's muse bridge which login flows it offers (read-only provisioning GETs)."""
    b = BASELINE["beeper"]
    token = open(os.path.expanduser(token_file)).read().strip()
    def get(url):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        return json.load(urllib.request.urlopen(req, timeout=20))
    try:
        mxid = get("https://matrix.beeper.com/_matrix/client/v3/account/whoami")["user_id"]
        q = "?user_id=" + urllib.parse.quote(mxid)
        flows = get(b["provision_base"] + "/login/flows" + q).get("flows", [])
        ids = sorted(f.get("id") for f in flows)
        record("beeper.login_flows", set(b["login_flows"]) <= set(ids), f"flows={ids}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):  # credential problem, not protocol drift
            record("beeper.login_flows", True, f"token rejected (HTTP {e.code}); refresh BEEPER_TOKEN_FILE "
                   "with scripts/capture/beeper_token.py", skipped=True)
        else:
            record("beeper.login_flows", False, f"HTTP {e.code}")
    except Exception as e:
        record("beeper.login_flows", False, f"{type(e).__name__}: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cookies", default=path_of(CFG, "MUSE_COOKIES"))
    ap.add_argument("--beeper-token-file", default=path_of(CFG, "BEEPER_TOKEN_FILE"),
                    help="file holding a Beeper Matrix access token (optional)")
    ap.add_argument("--offline", action="store_true", help="skip live stages")
    ap.add_argument("--report", help="write a JSON report here")
    a = ap.parse_args()
    try:
        import cryptography, websockets, zstandard, google.protobuf  # noqa: F401
    except ImportError as e:
        print(f"missing dependency: {e.name}; run: pip install -r requirements.txt", file=sys.stderr)
        return 2

    offline_stages()
    if a.offline:
        record("live", True, "--offline", skipped=True)
    else:
        asyncio.run(live_stages(a.cookies))
    if a.offline:
        record("beeper.login_flows", True, "--offline", skipped=True)
    elif a.beeper_token_file and os.path.exists(os.path.expanduser(a.beeper_token_file)):
        beeper_stage(a.beeper_token_file)
    else:
        record("beeper.login_flows", True, "no Beeper token file (BEEPER_TOKEN_FILE)", skipped=True)

    failed = [r for r in results if r["status"] == "fail"]
    report = {"baseline_captured": BASELINE["captured"],
              "accounts": {"muse_email": CFG.get("MUSE_EMAIL"), "beeper_email": CFG.get("BEEPER_EMAIL")}, "ran_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "passed": not failed, "stages": results}
    if a.report:
        os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
        json.dump(report, open(a.report, "w"), indent=2)
    print("RESULT:", "PASS" if not failed else f"FAIL ({', '.join(r['stage'] for r in failed)})")
    if any(r["stage"] == "live.cookies" and r["status"] == "fail" for r in results):
        return 2
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
