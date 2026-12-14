#!/usr/bin/env python3
"""Preflight for agents: what is ready, and what the human has to do before a live run.

Checks Python and dependencies, the repo-root .env, Chrome CDP with a muse.ai tab, the cookie
export, and the Beeper token. Prints no secret values. Lines tagged HUMAN need a person
(an OTP, a sign-in); lines tagged AGENT are commands the agent can run itself.

Usage: python scripts/doctor.py      Exit: 0 ready for live runs, 1 action needed.
"""
import json, os, stat, sys, time, urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from env_config import load_env, path_of  # noqa: E402

CFG = load_env()
todo = []


def line(ok, what, detail="", fix=None):
    print(f"[{'OK' if ok else '--'}] {what}" + (f": {detail}" if detail else ""))
    if not ok and fix:
        todo.append(fix)
    return ok


def main():
    line(sys.version_info >= (3, 10), "python", sys.version.split()[0], "AGENT install Python 3.10+")
    try:
        import cryptography, websockets, zstandard, google.protobuf, playwright  # noqa: F401
        line(True, "dependencies")
    except ImportError as e:
        line(False, "dependencies", f"missing {e.name}", "AGENT bash scripts/setup/bootstrap_vm.sh")
    env = os.path.exists(os.path.join(ROOT, ".env"))
    line(env, ".env", "present" if env else "missing", "AGENT cp .env.example .env")
    line(bool(CFG.get("MUSE_EMAIL")), "MUSE_EMAIL", "set" if CFG.get("MUSE_EMAIL") else "empty",
         "HUMAN give the MUSE_EMAIL of an account you own; the agent writes it to .env")
    line(bool(CFG.get("BEEPER_EMAIL")), "BEEPER_EMAIL", "set" if CFG.get("BEEPER_EMAIL") else "empty",
         "HUMAN give the BEEPER_EMAIL of an account you own; the agent writes it to .env  (optional)")

    cdp = CFG["CHROME_CDP"]
    try:
        tabs = json.load(urllib.request.urlopen(cdp + "/json/list", timeout=5))
        muse = [t for t in tabs if t.get("url", "").startswith("https://muse.ai")]
        line(True, "chrome cdp", cdp)
        line(bool(muse), "muse.ai tab", f"{len(muse)} open",
             f"AGENT open https://muse.ai in the Chrome at {cdp}")
    except Exception as e:
        line(False, "chrome cdp", f"{cdp} unreachable ({type(e).__name__})", "AGENT bash scripts/setup/bootstrap_vm.sh")

    ck_path = path_of(CFG, "MUSE_COOKIES")
    signin = (f"HUMAN relay the 6-digit OTP sent to {CFG.get('MUSE_EMAIL') or 'MUSE_EMAIL'} while the agent signs "
              f"in to muse.ai in that Chrome; then AGENT python scripts/capture/dumpcookies.py")
    if os.path.exists(ck_path):
        cookies = json.load(open(ck_path))
        sess = [c for c in cookies if c.get("name") == "hatch_sess"]
        mode = stat.S_IMODE(os.stat(ck_path).st_mode)
        line(mode & 0o077 == 0, "cookie file mode", oct(mode), f"AGENT chmod 600 {ck_path}")
        exp = sess[0].get("expires", -1) if sess else None
        fresh = bool(sess) and (exp in (-1, None) or exp > time.time())
        line(fresh, "hatch_sess", "present" + (f", expires {time.strftime('%Y-%m-%d', time.gmtime(exp))}"
             if sess and exp and exp > 0 else "") if sess else "missing or expired", signin)
    else:
        line(False, "cookie export", f"none at {ck_path}", signin)

    tok = path_of(CFG, "BEEPER_TOKEN_FILE")
    beeper_fix = (f"HUMAN relay the Beeper login code sent to {CFG.get('BEEPER_EMAIL') or 'BEEPER_EMAIL'} "
                  "(and the Beeper Recovery Key if prompted — enter directly or via a secure prompt, never in chat) "
                  "while signing in to Beeper Desktop (if already on Connect Chat Accounts with a 401 token, log out "
                  "and sign back in); then AGENT python scripts/capture/beeper_token.py  (optional)")
    if os.path.exists(tok):
        try:
            req = urllib.request.Request("https://matrix.beeper.com/_matrix/client/v3/account/whoami",
                                         headers={"Authorization": "Bearer " + open(tok).read().strip()})
            urllib.request.urlopen(req, timeout=10)
            line(True, "beeper token", "valid")
        except Exception as e:
            line(False, "beeper token", f"rejected ({getattr(e, 'code', type(e).__name__)})", beeper_fix)
    else:
        line(False, "beeper token", "none (optional)", beeper_fix)

    if todo:
        print("\nBefore a live run:")
        for t in dict.fromkeys(todo):
            print("  " + t)
    blocking = [t for t in todo if "(optional)" not in t]
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
