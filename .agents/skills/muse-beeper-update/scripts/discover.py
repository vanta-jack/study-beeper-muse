#!/usr/bin/env python3
"""Re-derive the Muse protocol surface from a fresh muse.ai bundle and diff it against the repo.

Steps (each can be skipped if its input is missing):
  1. chunks : list the JS chunks loaded by a signed-in muse.ai tab over Chrome CDP and download them
  2. routes : re-extract the RPC route table and diff it against docs/2026-12-03-study/rpc-routes.jsonl
  3. protos : re-extract embedded FileDescriptors and diff them against proto/*.proto.desc
  4. probes : grep the bundle for the invariants in protocol-baseline.json (Noise name, endpoints, cookies, gateway)
  5. beeper : ask Beeper's muse bridge for its login flows and diff against traces/.../bridge-flows.json

Read-only. Writes only under --work (default ./.drift, gitignored) and the --report file.

Usage:
  python .agents/skills/muse-beeper-update/scripts/discover.py [--cdp http://localhost:29229]
      [--chunks DIR] [--beeper-token-file PATH] [--work .drift] [--report .drift/report.json]

Defaults come from the repo-root .env (see .env.example): CHROME_CDP, BEEPER_TOKEN_FILE,
MUSE_EMAIL, BEEPER_EMAIL.
Exit code: 0 no drift, 1 drift found, 2 nothing could be checked.
"""
import argparse, concurrent.futures, filecmp, glob, json, os, re, shutil, subprocess, sys, urllib.error, urllib.parse, urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from env_config import load_env, path_of  # noqa: E402

CFG = load_env()
STUDY = os.path.join(ROOT, "docs", "2026-12-03-study")
BASELINE = json.load(open(os.path.join(STUDY, "protocol-baseline.json")))
ANALYSIS = os.path.join(ROOT, "scripts", "analysis")
CHUNK_URL = re.compile(r"^https://muse\.ai/_next/[A-Za-z0-9._/@-]+\.js$")
CHUNK_REF = re.compile(r"(?:/_next/|static/)[A-Za-z0-9._/@-]+\.js")

report = {"checks": {}, "drift": []}


# Drift severity decides patch vs rebuild (see SKILL.md "Patch or rebuild"):
#   additive - new surface; record it, nothing the client uses changed
#   breaking - something the client uses changed, but the architecture in WORKING-THEORY.md holds
#   model    - an assumption of the architecture itself is gone; patching the old client is wrong
CORE_PROBES = {"noise.protocol", "gateway.path", "http.session_cookie"}
CORE_DESCRIPTORS = {"noise_envelope.proto.desc", "noise_transport.proto.desc"}


def severity(area, what, **kw):
    if what in ("route table not found", "descriptors not found", "Noise protocol names in bundle"):
        return "model"
    if area == "probes":
        return "model" if kw.get("probe") in CORE_PROBES else "breaking"
    if area == "protos":
        if what == "missing from bundle" and kw.get("file") in CORE_DESCRIPTORS:
            return "model"
        return "breaking"
    if area == "routes":
        return "additive" if what == "added" or (what == "changed" and kw.get("method") not in BASELINE["routes"]) else "breaking"
    if area == "beeper":
        return "additive" if what == "login flow added" else "breaking"
    return "breaking"


def recommend(items, incomplete=False):
    sev = {i["severity"] for i in items}
    broken_areas = {i["area"] for i in items if i["severity"] == "breaking"}
    if "model" in sev or len(broken_areas) >= 3:
        return "rebuild"
    if "breaking" in sev:
        return "patch"
    if items:
        return "record"
    return "incomplete" if incomplete else "none"


def drift(area, what, **kw):
    sev = severity(area, what, **kw)
    report["drift"].append({"area": area, "what": what, "severity": sev, **kw})
    print(f"[DRIFT] {area} ({sev}): {what}" + (f" {kw}" if kw else ""), flush=True)


def check(area, status, detail=""):
    report["checks"][area] = {"status": status, "detail": detail}
    print(f"[{status.upper():5}] {area}" + (f": {detail}" if detail else ""), flush=True)


def list_chunks(cdp):
    import asyncio
    from playwright.async_api import async_playwright

    async def run():
        async with async_playwright() as p:
            b = await p.chromium.connect_over_cdp(cdp)
            for c in b.contexts:
                for pg in c.pages:
                    if urllib.parse.urlparse(pg.url).hostname == "muse.ai":
                        return await pg.evaluate("performance.getEntriesByType('resource').map(e=>e.name)")
        return None
    return asyncio.run(run())


def extract_chunk_urls(text):
    urls = set()
    for m in CHUNK_REF.findall(text):
        path = m if m.startswith("/_next/") else "/_next/" + m
        u = "https://muse.ai" + path
        if CHUNK_URL.match(u):
            urls.add(u)
    return urls


def list_chunks_http(cookies_file=None):
    hdrs = {"User-Agent": "Mozilla/5.0"}
    if cookies_file and os.path.exists(os.path.expanduser(cookies_file)):
        try:
            cookies = json.load(open(os.path.expanduser(cookies_file)))
            pairs = [f"{c['name']}={c['value']}" for c in cookies if "muse.ai" in c.get("domain", "")]
            if pairs:
                hdrs["Cookie"] = "; ".join(pairs)
        except Exception:
            pass

    def fetch(url):
        req = urllib.request.Request(url, headers=hdrs)
        return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")

    html = fetch("https://muse.ai/")
    seen = extract_chunk_urls(html)
    frontier = set(seen)
    visited = set()
    # One hop from HTML entry chunks covers lazy Turbopack/Next.js chunks (including proto descriptors)
    for _ in range(1):
        batch = sorted(frontier - visited)
        if not batch:
            break
        visited.update(batch)
        next_frontier = set()
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            futs = [pool.submit(fetch, u) for u in batch]
            for fut in concurrent.futures.as_completed(futs):
                try:
                    found = extract_chunk_urls(fut.result())
                except Exception:
                    continue
                new_urls = found - seen
                seen.update(new_urls)
                next_frontier.update(new_urls)
        frontier = next_frontier
    return sorted(seen)


def step_chunks(a):
    if a.chunks:
        n = len(glob.glob(os.path.join(a.chunks, "*.js")))
        check("chunks", "ok" if n else "skip", f"{n} chunks from {a.chunks}")
        return a.chunks if n else None
    source = "cdp"
    urls = None
    cdp_err = None
    try:
        urls = list_chunks(a.cdp)
    except Exception as e:
        cdp_err = type(e).__name__
    if not urls:
        try:
            urls = list_chunks_http(a.cookies)
            source = "http"
        except Exception as e:
            detail = f"CDP {a.cdp} unavailable ({cdp_err or 'no muse.ai tab'}) and HTTP fallback failed ({type(e).__name__}); pass --chunks"
            check("chunks", "skip", detail)
            return None
    if not urls:
        check("chunks", "skip", f"no muse.ai JS chunks found over CDP ({a.cdp}) or HTTP")
        return None
    urls = sorted({u.split("?")[0] for u in urls if CHUNK_URL.match(u.split("?")[0])})
    old = {l.strip() for l in open(os.path.join(ANALYSIS, "js-chunk-urls.txt")) if CHUNK_URL.match(l.strip())}
    lst = os.path.join(a.work, "js-chunk-urls.txt")
    open(lst, "w").write("\n".join(urls) + "\n")
    out = os.path.join(a.work, "js-chunks")
    shutil.rmtree(out, ignore_errors=True)  # a chunk dropped by a newer bundle must not linger here
    os.makedirs(out, exist_ok=True)
    subprocess.run(["bash", os.path.join(ANALYSIS, "fetch_js_chunks.sh"), lst, out], check=True,
                   stdout=subprocess.DEVNULL)
    new = set(urls)
    report["chunk_urls"] = {"added": len(new - old), "removed": len(old - new), "total": len(new), "source": source}
    check("chunks", "ok", f"{len(new)} chunks via {source} ({len(new - old)} new hashes vs js-chunk-urls.txt)")
    return out


def load_routes(lines):
    return {r["method"]: r for r in (json.loads(l) for l in lines if l.strip())}


def step_routes(chunks, work):
    out = subprocess.run([sys.executable, os.path.join(ANALYSIS, "grep_rpc_routes.py"), chunks],
                         capture_output=True, text=True, check=True).stdout
    open(os.path.join(work, "rpc-routes.jsonl"), "w").write(out)
    new, old = load_routes(out.splitlines()), load_routes(open(os.path.join(STUDY, "rpc-routes.jsonl")))
    if not new:
        check("routes", "fail", "route regex matched nothing: the bundle format changed, update grep_rpc_routes.py")
        drift("routes", "route table not found")
        return
    for m in sorted(new.keys() - old.keys()):
        drift("routes", "added", method=m, path=new[m]["path"])
    for m in sorted(old.keys() - new.keys()):
        drift("routes", "removed", method=m, path=old[m]["path"])
    for m in sorted(new.keys() & old.keys()):
        if new[m] != old[m]:
            drift("routes", "changed", method=m, old=old[m], new=new[m])
    for m, want in BASELINE["routes"].items():
        got = new.get(m)
        if not got or any(got.get(k) != v for k, v in want.items()):
            drift("routes", "baseline route moved", method=m, want=want, got=got)
    check("routes", "ok", f"{len(new)} routes (baseline table {len(old)})")


def step_protos(chunks, work):
    out = os.path.join(work, "proto")
    shutil.rmtree(out, ignore_errors=True)
    subprocess.run([sys.executable, os.path.join(ANALYSIS, "extract_protos.py"), chunks, out], check=True,
                   stdout=subprocess.DEVNULL)
    new = {os.path.basename(p) for p in glob.glob(os.path.join(out, "*.desc"))}
    old = {os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "proto", "*.desc"))}
    if not new:
        check("protos", "fail", "no embedded descriptors found")
        drift("protos", "descriptors not found")
        return
    for n in sorted(old - new):
        drift("protos", "missing from bundle", file=n)
    for n in sorted(new & old):
        if not filecmp.cmp(os.path.join(out, n), os.path.join(ROOT, "proto", n), shallow=False):
            drift("protos", "changed", file=n, diff=f"diff proto/{n[:-5]} {os.path.relpath(out, ROOT)}/{n[:-5]}")
    report["protos_not_tracked"] = sorted(new - old)
    check("protos", "ok", f"{len(new & old)}/{len(old)} tracked descriptors found, {len(new - old)} untracked in bundle")


def step_probes(chunks):
    blob = "".join(open(f, encoding="utf-8", errors="replace").read() for f in glob.glob(os.path.join(chunks, "*.js")))
    h, g, n = BASELINE["http"], BASELINE["gateway"], BASELINE["noise"]
    probes = {
        "noise.protocol": n["protocol"], "http.auth_check": h["auth_check"], "http.vm_wake": h["vm_wake"],
        "http.gateway_token": h["gateway_token"], "http.session_bootstrap": h["session_bootstrap"],
        "http.session_cookie": h["session_cookie"], "gateway.path": urllib.parse.urlparse(g["ws"]).path,
        "gateway.app_id": g["app_id"], "framing.max_chunk": str(BASELINE["framing"]["max_chunk"]),
    }
    missing = [k for k, v in probes.items() if v not in blob]
    for k in missing:
        drift("probes", "baseline string no longer in bundle", probe=k, value=probes[k])
    found = sorted(set(re.findall(r"Noise_[A-Za-z0-9]+_[A-Za-z0-9]+_[A-Za-z0-9]+_[A-Za-z0-9]+", blob)))
    if found and n["protocol"] not in found:
        drift("probes", "Noise protocol names in bundle", found=found)
    elif len(found) > 1:
        report["noise_names_extra"] = [f for f in found if f != n["protocol"]]
    check("probes", "ok", f"{len(probes) - len(missing)}/{len(probes)} baseline strings present")


def step_beeper(token_file):
    b = BASELINE["beeper"]
    token = open(os.path.expanduser(token_file)).read().strip()

    def get(url):
        return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}), timeout=20))
    try:
        mxid = get("https://matrix.beeper.com/_matrix/client/v3/account/whoami")["user_id"]
        flows = get(b["provision_base"] + "/login/flows?user_id=" + urllib.parse.quote(mxid)).get("flows", [])
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):  # credential problem, not protocol drift
            check("beeper", "skip", f"token rejected (HTTP {e.code})")
            return
        check("beeper", "fail", f"HTTP {e.code} from the bridge provisioning API")
        drift("beeper", "provisioning endpoint moved", status=e.code)
        return
    except Exception as e:
        check("beeper", "skip", f"{type(e).__name__}: {e}")
        return
    new = {f.get("id"): f for f in flows}
    for fid in sorted(set(b["login_flows"]) - new.keys()):
        drift("beeper", "login flow removed", flow=fid)
    for fid in sorted(new.keys() - set(b["login_flows"])):
        drift("beeper", "login flow added", flow=fid, name=new[fid].get("name"))
    ver = None
    try:
        who = get("https://api.beeper.com/whoami")
        ver = who.get("user", {}).get("bridges", {}).get(b["bridge"], {}).get("version")
        if ver:
            report["beeper_bridge_version"] = ver
    except Exception:
        pass
    detail = f"flows={sorted(new)}" + (f" version={ver.split()[1]}" if ver and len(ver.split()) > 1 else "")
    check("beeper", "ok", detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cdp", default=CFG["CHROME_CDP"])
    ap.add_argument("--chunks", help="use an existing directory of muse.ai JS chunks instead of CDP/HTTP")
    ap.add_argument("--cookies", default=path_of(CFG, "MUSE_COOKIES"))
    ap.add_argument("--beeper-token-file", default=path_of(CFG, "BEEPER_TOKEN_FILE"))
    ap.add_argument("--work", default=os.path.join(ROOT, ".drift"))
    ap.add_argument("--report")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)

    chunks = step_chunks(a)
    if chunks:
        step_routes(chunks, a.work)
        step_protos(chunks, a.work)
        step_probes(chunks)
    if a.beeper_token_file and os.path.exists(os.path.expanduser(a.beeper_token_file)):
        step_beeper(a.beeper_token_file)
    else:
        check("beeper", "skip", "no Beeper token file (BEEPER_TOKEN_FILE / --beeper-token-file)")

    incomplete = report["checks"].get("chunks", {}).get("status") == "skip"
    report["recommendation"] = recommend(report["drift"], incomplete=incomplete)
    report["baseline_captured"] = BASELINE["captured"]
    report["accounts"] = {"muse_email": CFG.get("MUSE_EMAIL"), "beeper_email": CFG.get("BEEPER_EMAIL")}
    json.dump(report, open(a.report or os.path.join(a.work, "report.json"), "w"), indent=2)
    ran = [k for k, v in report["checks"].items() if v["status"] != "skip"]
    print(f"RESULT: {len(report['drift'])} drift item(s) across {ran or 'no checks'}; "
          f"recommendation={report['recommendation']}")
    if report["drift"]:
        print("NEXT: stop for explicit human confirmation before any patch or rebuild "
              "(present the drift, your findings and the proposed plan; see SKILL.md section 3)")
    elif incomplete:
        print("NEXT: bundle discovery was skipped (incomplete scan); do not conclude no drift until chunks are checked")
    if not ran or (incomplete and not report["drift"]):
        return 2
    return 1 if report["drift"] else 0


if __name__ == "__main__":
    sys.exit(main())
