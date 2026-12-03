"""Shared config for the pipeline and the agent skills: reads the repo-root .env (see .env.example).

Real environment variables win over .env, so CI and agents can override without editing files.
Values are plain identifiers (emails, paths) — secrets never belong in .env.
"""
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULTS = {"MUSE_COOKIES": "~/capture/secrets/cookies.json",
            "BEEPER_TOKEN_FILE": "~/capture/secrets/beeper_token.txt",
            "CHROME_CDP": "http://localhost:29229"}


def load_env(path=None):
    """Return the merged config and export it into os.environ (without overwriting real env vars)."""
    cfg = dict(DEFAULTS)
    fn = path or os.path.join(ROOT, ".env")
    if os.path.exists(fn):
        for line in open(fn):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                cfg[k.strip()] = v
    cfg.update({k: v for k, v in os.environ.items() if k in cfg or k in ("MUSE_EMAIL", "BEEPER_EMAIL")})
    for k, v in cfg.items():
        os.environ.setdefault(k, v)
    return cfg


def path_of(cfg, key):
    return os.path.expanduser(cfg.get(key) or DEFAULTS.get(key, ""))
