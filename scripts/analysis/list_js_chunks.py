import asyncio,json
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b=await p.chromium.connect_over_cdp("http://localhost:29229")
        for c in b.contexts:
            for pg in c.pages:
                if 'muse.ai' in pg.url:
                    r=await pg.evaluate("performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.includes('.js'))")
                    print("\n".join(r))
asyncio.run(main())
