import asyncio,json,os,sys,tempfile
sys.path.insert(0,os.path.join(os.path.dirname(__file__),".."))
from env_config import load_env, path_of
CFG=load_env()
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.connect_over_cdp(CFG["CHROME_CDP"])
        ck=[]
        for c in b.contexts: ck+=await c.cookies()
        ck=[c for c in ck if 'muse' in c['domain'] or 'meta' in c['domain']]
        path=path_of(CFG,'MUSE_COOKIES')
        os.makedirs(os.path.dirname(path),exist_ok=True)
        # mkstemp creates the file 0600; os.replace swaps it in atomically, so the old export
        # is never truncated and never keeps looser permissions.
        fd,tmp=tempfile.mkstemp(dir=os.path.dirname(path),prefix='.cookies-')
        with open(fd,'w') as f: json.dump(ck,f)
        os.replace(tmp,path)
        for c in ck: print(c['domain'],c['name'],len(c['value']),c.get('httpOnly'),c.get('expires'))
asyncio.run(main())
