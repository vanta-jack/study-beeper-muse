import asyncio,json,os
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.connect_over_cdp("http://localhost:29229")
        ck=[]
        for c in b.contexts: ck+=await c.cookies()
        ck=[c for c in ck if 'muse' in c['domain'] or 'meta' in c['domain']]
        path=os.path.expanduser(os.environ.get('MUSE_COOKIES','~/capture/secrets/cookies.json'))
        json.dump(ck,open(path,'w')); os.chmod(path,0o600)
        for c in ck: print(c['domain'],c['name'],len(c['value']),c.get('httpOnly'),c.get('expires'))
asyncio.run(main())
