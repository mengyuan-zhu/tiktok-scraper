"""
login.py — One-time TikTok login helper.

Opens a real browser window, waits for you to log in to TikTok,
detects login automatically, saves the session, then closes.

Called by the Streamlit app (Session tab) — you don't need to run this manually.
"""

import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright

SESSION_FILE  = Path(__file__).parent / "tiktok_session.json"
MAX_WAIT_SEC  = 300   # give the user up to 5 minutes to log in
POLL_INTERVAL = 2     # seconds between login-detection checks


async def main():
    print("Opening browser — please log in to TikTok.")
    print("This window will close automatically once login is detected.\n")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )
        page = await context.new_page()

        await page.goto("https://www.tiktok.com", wait_until="domcontentloaded", timeout=30_000)
        print("TikTok loaded. Waiting for you to log in…\n")

        # Login selectors — any of these appearing means the user is logged in
        LOGIN_SELECTORS = [
            '[data-e2e="profile-icon"]',
            '[data-e2e="nav-profile"]',
            '[data-e2e="profile-avatar"]',
            'a[href*="/profile"]',
        ]

        for tick in range(MAX_WAIT_SEC // POLL_INTERVAL):
            await asyncio.sleep(POLL_INTERVAL)

            logged_in = False
            for selector in LOGIN_SELECTORS:
                el = await page.query_selector(selector)
                if el:
                    logged_in = True
                    break

            elapsed = tick * POLL_INTERVAL
            if elapsed % 20 == 0 and elapsed > 0:
                print(f"Still waiting… ({elapsed}s elapsed)")

            if logged_in:
                print("\nLogin detected! Saving session…")
                storage = await context.storage_state()
                with open(SESSION_FILE, "w", encoding="utf-8") as f:
                    json.dump(storage, f, indent=2)
                print(f"Session saved → {SESSION_FILE.name}")
                print("You can now close this script and use the Scrape tab.")
                await browser.close()
                return

        print(f"\nTimeout: no login detected after {MAX_WAIT_SEC}s. Please try again.")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
