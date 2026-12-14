import asyncio, os, sys
from playwright.async_api import async_playwright

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from env_config import load_env  # noqa: E402


async def main():
    cdp = sys.argv[1] if len(sys.argv) > 1 else load_env()["CHROME_CDP"]
    async with async_playwright() as p:
        b = await p.chromium.connect_over_cdp(cdp)
        for c in b.contexts:
            for pg in c.pages:
                if "muse.ai" in pg.url:
                    r = await pg.evaluate(
                        "performance.getEntriesByType('resource').map(e=>e.name).filter(n=>n.includes('.js'))"
                    )
                    print("\n".join(r))


if __name__ == "__main__":
    asyncio.run(main())
