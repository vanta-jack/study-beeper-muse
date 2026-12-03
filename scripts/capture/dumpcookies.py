import asyncio,json,os
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.connect_over_cdp("http://localhost:29229")
        ck=[]
        for c in b.contexts: ck+=await c.cookies()
        ck=[c for c in ck if 'muse' in c['domain'] or 'meta' in c['domain']]
        path=os.path.expanduser(os.environ.get('MUSE_COOKIES','~/capture/secrets/cookies.json'))
        os.makedirs(os.path.dirname(path),exist_ok=True)
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        os.fchmod(fd,0o600)  # O_CREAT keeps an existing file's mode
        with open(fd,'w') as f: json.dump(ck,f)
        for c in ck: print(c['domain'],c['name'],len(c['value']),c.get('httpOnly'),c.get('expires'))
asyncio.run(main())
