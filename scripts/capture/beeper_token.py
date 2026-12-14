"""Copy the Beeper Desktop Matrix access token into BEEPER_TOKEN_FILE (0600) for read-only bridge checks.

Reads the signed-in Beeper Desktop profile on this machine (default ~/.config/BeeperTexts).
Prints only the token length. Usage: python scripts/capture/beeper_token.py [--profile DIR]
"""
import argparse, glob, os, re, sys, tempfile, urllib.error, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from env_config import load_env, path_of

TOKEN = re.compile(rb"syt_[A-Za-z0-9_]{20,}")


def candidates(profile):
    files = glob.glob(os.path.join(profile, "Local Storage", "leveldb", "*")) + \
        glob.glob(os.path.join(profile, "account.db*")) + glob.glob(os.path.join(profile, "index.db*"))
    seen = []
    for f in files:
        try:
            for t in TOKEN.findall(open(f, "rb").read()):
                if t not in seen:
                    seen.append(t)
        except OSError:
            pass
    return [t.decode() for t in seen]


def valid(token):
    req = urllib.request.Request("https://matrix.beeper.com/_matrix/client/v3/account/whoami",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except urllib.error.HTTPError:
        return False


def default_profile():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/BeeperTexts")
    return os.path.expanduser("~/.config/BeeperTexts")


def main():
    cfg = load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=default_profile())
    a = ap.parse_args()
    toks = candidates(a.profile)
    good = next((t for t in toks if valid(t)), None)
    if not good:
        print(f"no valid Beeper token among {len(toks)} candidate(s); sign in to Beeper Desktop as "
              f"{cfg.get('BEEPER_EMAIL') or 'BEEPER_EMAIL'} and retry", file=sys.stderr)
        return 1
    path = path_of(cfg, "BEEPER_TOKEN_FILE")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".beeper-")
    with open(fd, "w") as f:
        f.write(good)
    os.replace(tmp, path)
    print(f"saved token ({len(good)} chars) to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
