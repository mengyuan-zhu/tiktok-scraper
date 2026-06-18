"""
TikTok scraper — Playwright network-interception approach.

How it works
------------
1. Reads keywords from keywords.yaml
2. On first run: opens a real browser window → you log in manually → cookies saved
   On subsequent runs: reloads saved cookies (no manual login needed)
3. For each query: navigates to TikTok search, clicks the Videos tab,
   intercepts the internal JSON API responses (more reliable than DOM parsing),
   scrolls to load more, saves raw data to output/raw/<query>_<timestamp>.jsonl
4. Run cleaner.py afterwards to produce cleaned_data.csv

Setup
-----
    pip install -r requirements.txt
    playwright install chromium

Usage
-----
    python scraper.py
"""

import asyncio
import json
import random
import re
import sys
from datetime import datetime
from pathlib import Path

import yaml
from playwright.async_api import async_playwright, Response

# ── paths ──────────────────────────────────────────────────────────────────
BASE_DIR    = Path(__file__).parent
RAW_DIR     = BASE_DIR / "output" / "raw"
COOKIES_FILE = BASE_DIR / "tiktok_session.json"
RAW_DIR.mkdir(parents=True, exist_ok=True)


# ── config loading ──────────────────────────────────────────────────────────

def load_config() -> dict:
    with open(BASE_DIR / "keywords.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_queries(config: dict) -> list[dict]:
    """Return a flat list of query dicts from the `searches` list in keywords.yaml.

    Each entry is either:
      - a dict: {query: "AI History, Queen", mode: "hashtag"|"keyword"}
      - a plain string (legacy): treated as keyword mode

    keyword mode → "AI History Queen"
    hashtag mode → "#AIHistory #Queen"
    """
    queries = []
    for item in config.get("searches", []):
        if isinstance(item, str):
            query_str, mode = item.strip(), "keyword"
        elif isinstance(item, dict):
            query_str = str(item.get("query", "")).strip()
            mode      = item.get("mode", "keyword")
        else:
            continue

        if not query_str:
            continue

        keywords = [k.strip() for k in query_str.split(",") if k.strip()]
        if not keywords:
            continue

        if mode == "hashtag":
            query = " ".join("#" + kw.replace(" ", "") for kw in keywords)
        else:
            query = " ".join(keywords)

        queries.append({
            "query":    query,
            "type":     "single" if len(keywords) == 1 else "combined",
            "keywords": keywords,
            "mode":     mode,
        })
    return queries


# ── network interception ────────────────────────────────────────────────────

# TikTok internal API patterns that carry search-result video objects
_SEARCH_URL_PATTERNS = re.compile(
    r"tiktok\.com/api/search"
    r"|tiktok\.com/api/recommend"
    r"|tiktok\.com/api/item_list"
)


def _extract_videos(data: dict) -> list[dict]:
    """Pull video items out of a TikTok API response regardless of shape."""
    items = []

    # shape A: {"data": [{"type": 1, "item": {...}}, ...]}
    raw_list = data.get("data") or []
    if isinstance(raw_list, list):
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            if "item" in entry and isinstance(entry["item"], dict):
                items.append(entry["item"])
            elif "id" in entry:        # already a bare video object
                items.append(entry)

    # shape B: {"item_list": [...]} or {"itemList": [...]}
    for key in ("item_list", "itemList"):
        lst = data.get(key)
        if isinstance(lst, list):
            items.extend(lst)

    # deduplicate by id
    seen, unique = set(), []
    for v in items:
        vid = str(v.get("id", ""))
        if vid and vid not in seen:
            seen.add(vid)
            unique.append(v)

    return unique


# ── per-query scraping ──────────────────────────────────────────────────────

async def scrape_query(page, query_info: dict, settings: dict) -> list[dict]:
    captured: list[dict] = []
    max_videos = settings.get("max_videos_per_query", 0)
    scroll_rounds = settings.get("scroll_rounds", 6)
    scroll_delay  = settings.get("delay_between_scrolls", {"min": 2, "max": 5})

    async def on_response(response: Response):
        if not _SEARCH_URL_PATTERNS.search(response.url):
            return
        if response.status != 200:
            return
        ct = response.headers.get("content-type", "")
        if "json" not in ct:
            return
        try:
            data = await response.json()
            videos = _extract_videos(data)
            captured.extend(videos)
        except Exception:
            pass

    page.on("response", on_response)

    query_str = query_info["query"]
    encoded   = query_str.replace(" ", "%20")
    url       = f"https://www.tiktok.com/search?q={encoded}"

    print(f"  → navigating to search: {query_str!r}")
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
    except Exception as e:
        print(f"  ⚠ navigation timeout or error: {e}")

    await asyncio.sleep(random.uniform(2, 4))

    # Click the "Videos" tab so we get video-only results
    try:
        videos_tab = page.get_by_role("tab", name=re.compile(r"Videos?", re.I))
        if await videos_tab.count() > 0:
            await videos_tab.first.click()
            await asyncio.sleep(random.uniform(1.5, 3))
    except Exception:
        pass

    # Scroll to trigger pagination
    for i in range(scroll_rounds):
        if max_videos and len(captured) >= max_videos:
            break
        await page.evaluate("window.scrollBy(0, window.innerHeight * 2.5)")
        wait = random.uniform(scroll_delay["min"], scroll_delay["max"])
        await asyncio.sleep(wait)
        print(f"     scroll {i+1}/{scroll_rounds} — {len(captured)} videos captured so far")

    page.remove_listener("response", on_response)

    if max_videos:
        captured = captured[:max_videos]

    return captured


# ── session management ──────────────────────────────────────────────────────

async def verify_session(page) -> None:
    """Navigate to TikTok home and confirm the session is active."""
    await page.goto("https://www.tiktok.com", wait_until="domcontentloaded", timeout=30_000)
    await asyncio.sleep(3)

    LOGIN_SELECTORS = [
        '[data-e2e="profile-icon"]',
        '[data-e2e="nav-profile"]',
        '[data-e2e="profile-avatar"]',
    ]
    logged_in = False
    for sel in LOGIN_SELECTORS:
        if await page.query_selector(sel) is not None:
            logged_in = True
            break
    if logged_in:
        print("Session active.")
    else:
        print("Warning: could not confirm login status — session may have expired.")
        print("If scraping fails, go to the Session tab in the web app to log in again.")


# ── main ────────────────────────────────────────────────────────────────────

async def main():
    config  = load_config()
    queries = build_queries(config)

    if not queries:
        print("No keywords found in keywords.yaml. Please fill in your keywords and re-run.")
        sys.exit(0)

    if not COOKIES_FILE.exists():
        print("ERROR: No TikTok session found.")
        print("Please log in first via the Session tab in the web app (streamlit run app.py),")
        print("or run:  python login.py")
        sys.exit(1)

    settings = config.get("settings", {})
    search_delay = settings.get("delay_between_searches", {"min": 5, "max": 12})

    print(f"Loaded {len(queries)} quer{'y' if len(queries)==1 else 'ies'}:")
    for q in queries:
        print(f"  [{q['type']}] {q['query']!r}")
    print()

    # Each run gets its own subfolder so the cleaner never mixes sessions
    session_ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = RAW_DIR / session_ts
    session_dir.mkdir(parents=True, exist_ok=True)
    print(f"Session folder: output/raw/{session_ts}/\n")

    async with async_playwright() as p:
        print(f"Loading saved session from {COOKIES_FILE.name}")
        with open(COOKIES_FILE) as f:
            storage_state = json.load(f)

        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            storage_state=storage_state,
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
        )

        page = await context.new_page()
        await verify_session(page)

        all_results: list[dict] = []

        for idx, query_info in enumerate(queries, 1):
            print(f"\n[{idx}/{len(queries)}] Scraping: {query_info['query']!r}")

            videos = await scrape_query(page, query_info, settings)

            # Build records with metadata
            collected_at = datetime.now().isoformat()
            records = [
                {
                    "query":        query_info["query"],
                    "query_type":   query_info["type"],
                    "keywords":     query_info["keywords"],
                    "collected_at": collected_at,
                    "video_data":   v,
                }
                for v in videos
            ]

            # Save per-query JSONL into this session's subfolder
            safe_q   = re.sub(r"[^\w\-]", "_", query_info["query"])[:60]
            out_path = session_dir / f"{safe_q}.jsonl"
            with open(out_path, "w", encoding="utf-8") as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

            print(f"  ✓ {len(videos)} videos → {out_path.name}")
            all_results.extend(records)

            if idx < len(queries):
                wait = random.uniform(search_delay["min"], search_delay["max"])
                print(f"  (waiting {wait:.1f}s before next query…)")
                await asyncio.sleep(wait)

        await browser.close()

    # Summary
    print(f"\n{'='*60}")
    print(f"Done. {len(all_results)} total video records across {len(queries)} quer{'y' if len(queries)==1 else 'ies'}.")
    print(f"Raw files in: {RAW_DIR}")
    print(f"Run  python cleaner.py  to produce cleaned_data.csv")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())
