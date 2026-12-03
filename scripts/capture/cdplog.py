"""Log HTTP and WebSocket traffic from a Chrome over CDP to a 0600 JSONL file.

Usage: cdplog.py <cdp-url> <out.jsonl> [--reload]

Sockets that were already open when the logger attached are invisible to it (CDP only reports
frames for sockets it saw open). Start it before signing in, or pass --reload to reload the
muse.ai tabs after attaching so their gateway socket reconnects under capture.
"""
import asyncio, json, os, sys, time
from playwright.async_api import async_playwright
# The capture holds live cookies and tokens: keep it owner-readable only.
OUT = open(os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a")
def log(kind, **kw):
    kw["t"] = time.time(); kw["kind"] = kind
    OUT.write(json.dumps(kw) + "\n"); OUT.flush()
async def hook(page):
    async def on_resp(r):
        req = r.request
        body = None
        try:
            if req.resource_type in ("xhr", "fetch", "other", "document"):
                b = await r.body(); body = b[:20000].decode("utf-8", "replace")
        except Exception as e:
            body = f"<err {e}>"
        log("http", method=req.method, url=req.url, status=r.status,
            req_headers=await req.all_headers(), post=(req.post_data or "")[:20000],
            resp_headers=await r.all_headers(), body=body)
    page.on("response", lambda r: asyncio.ensure_future(on_resp(r)))
    def on_ws(ws):
        log("ws_open", url=ws.url)
        ws.on("framesent", lambda p: log("ws_sent", url=ws.url, data=str(p)[:20000]))
        ws.on("framereceived", lambda p: log("ws_recv", url=ws.url, data=str(p)[:20000]))
    page.on("websocket", on_ws)
async def main():
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(sys.argv[1])
        for c in b.contexts:
            for pg in c.pages: await hook(pg)
            c.on("page", lambda pg: asyncio.ensure_future(hook(pg)))
        log("started", pages=[pg.url for c in b.contexts for pg in c.pages])
        if "--reload" in sys.argv[3:]:
            for c in b.contexts:
                for pg in c.pages:
                    if pg.url.startswith("https://muse.ai"):
                        await pg.reload()
                        log("reloaded", url=pg.url)
        else:
            print("cdplog: sockets opened before now are not captured; use --reload to reopen them", file=sys.stderr)
        while True: await asyncio.sleep(3600)
asyncio.run(main())
