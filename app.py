"""
TikTok Scraper — Streamlit Web App

Run with:
    streamlit run app.py
"""

import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st
import yaml

# ── paths ────────────────────────────────────────────────────────────────────

BASE_DIR      = Path(__file__).parent
KEYWORDS_FILE = BASE_DIR / "keywords.yaml"
SESSION_FILE  = BASE_DIR / "tiktok_session.json"
RAW_DIR       = BASE_DIR / "output" / "raw"
OUT_DIR       = BASE_DIR / "output"

RAW_DIR.mkdir(parents=True, exist_ok=True)
OUT_DIR.mkdir(parents=True, exist_ok=True)

LOGIN_LOG  = OUT_DIR / "login.log"
SCRAPE_LOG = OUT_DIR / "scrape.log"
CLEAN_LOG  = OUT_DIR / "clean.log"

# ── page config ──────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="TikTok Scraper",
    page_icon="🎬",
    layout="wide",
)

# ── helpers ──────────────────────────────────────────────────────────────────

def load_searches_from_file() -> list[dict]:
    """Read searches from keywords.yaml. Returns list of {query, mode} dicts."""
    if not KEYWORDS_FILE.exists():
        return [{"query": "", "mode": "keyword"}]
    with open(KEYWORDS_FILE, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    raw = cfg.get("searches", [])
    result = []
    for item in raw:
        if isinstance(item, str):
            s = item.strip()
            if s:
                result.append({"query": s, "mode": "keyword"})
        elif isinstance(item, dict):
            q = str(item.get("query", "")).strip()
            m = item.get("mode", "keyword")
            if q:
                result.append({"query": q, "mode": m})
    return result if result else [{"query": "", "mode": "keyword"}]


def load_settings_from_file() -> dict:
    if not KEYWORDS_FILE.exists():
        return {}
    with open(KEYWORDS_FILE, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    return cfg.get("settings", {})


def save_searches_to_file(searches: list[dict]):
    """Write searches (list of {query, mode}) to keywords.yaml, preserving settings."""
    existing_settings = load_settings_from_file()
    clean = [s for s in searches if s.get("query", "").strip()]
    with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
        yaml.dump(
            {"searches": clean, "settings": existing_settings},
            f, allow_unicode=True, sort_keys=False,
        )


def save_settings_to_file(max_videos: int, scroll_rounds: int):
    if not KEYWORDS_FILE.exists():
        cfg = {"searches": [], "settings": {}}
    else:
        with open(KEYWORDS_FILE, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    cfg.setdefault("settings", {})
    cfg["settings"]["max_videos_per_query"] = max_videos
    cfg["settings"]["scroll_rounds"] = scroll_rounds
    cfg["settings"].setdefault("delay_between_searches", {"min": 5, "max": 12})
    cfg["settings"].setdefault("delay_between_scrolls",  {"min": 2, "max": 5})
    with open(KEYWORDS_FILE, "w", encoding="utf-8") as f:
        yaml.dump(cfg, f, allow_unicode=True, sort_keys=False)


def format_query_preview(item: dict) -> str:
    """Return the actual TikTok search string for a {query, mode} dict."""
    parts = [k.strip() for k in item["query"].split(",") if k.strip()]
    if item["mode"] == "hashtag":
        return " ".join("#" + p.replace(" ", "") for p in parts)
    else:
        return " ".join(parts)


def is_logged_in() -> bool:
    return SESSION_FILE.exists()


def run_to_log(cmd: list[str], log_path: Path):
    with open(log_path, "w", encoding="utf-8", buffering=1) as lf:
        proc = subprocess.Popen(
            cmd, stdout=lf, stderr=subprocess.STDOUT,
            text=True, cwd=str(BASE_DIR),
        )
        ret = proc.wait()
        lf.write(f"\n[Process exited with code {ret}]\n")


def read_log(log_path: Path) -> str:
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8", errors="replace")


def all_csvs() -> list[Path]:
    return sorted(OUT_DIR.glob("cleaned_data_*.csv"), reverse=True)


# ── session state init ────────────────────────────────────────────────────────

if "searches" not in st.session_state:
    st.session_state.searches = load_searches_from_file()

for key, val in {
    "login_running": False,
    "scraping":      False,
    "cleaning":      False,
    "scrape_done":   False,
}.items():
    if key not in st.session_state:
        st.session_state[key] = val

# ── header ───────────────────────────────────────────────────────────────────

st.title("🎬 TikTok Scraper")
badge = "✅ Logged in" if is_logged_in() else "⚠️ Not logged in — go to **Session** tab"
st.caption(badge)
st.divider()

tab_kw, tab_session, tab_scrape, tab_results = st.tabs([
    "🗝️  Keywords", "🔐  Session", "▶️  Scrape", "📊  Results",
])

# ═══════════════════════════════════════════════════════════════════
# TAB 1 — KEYWORDS
# ═══════════════════════════════════════════════════════════════════

with tab_kw:
    st.subheader("Keyword Configuration")

    with st.expander("ℹ️  How rows and search modes work", expanded=True):
        st.markdown(
            "**One row = one search on TikTok.**\n\n"
            "Use **commas within a row** to combine multiple terms into that one search. "
            "Each row also has a **search mode**:\n\n"
            "| Mode | What you type in one row | What TikTok searches |\n"
            "|---|---|---|\n"
            "| **🔍 Keyword** | `AI, Woman, History` | `AI Woman History` — searches titles & captions |\n"
            "| **# Hashtag** | `AI, Woman, History` | `#AI #Woman #History` — searches by hashtag |\n\n"
            "⚠️ **Common mistake:** putting each keyword on a separate row runs them as "
            "**separate searches**, not combined. Put all related terms in **one row** to search them together.\n\n"
            "✅ If you already have a combined row (e.g. `AI, Woman, History`), "
            "**do not also add `AI`, `Woman`, `History` as separate rows** — that would run 4 searches instead of 1."
        )

    st.divider()

    searches = st.session_state.searches
    to_delete = []

    # Column headers
    h1, h2, h3 = st.columns([5, 2, 1])
    h1.caption("Keywords (comma-separated)")
    h2.caption("Search mode")

    for i, item in enumerate(searches):
        c_input, c_mode, c_btn = st.columns([5, 2, 1])

        with c_input:
            new_query = st.text_input(
                label=f"search_{i}",
                value=item["query"],
                placeholder="e.g.  AI, Woman, History  (commas = combined into ONE search)",
                key=f"q_{i}",
                label_visibility="collapsed",
            )
            searches[i]["query"] = new_query

        with c_mode:
            new_mode = st.selectbox(
                label=f"mode_{i}",
                options=["keyword", "hashtag"],
                format_func=lambda x: "🔍 Keyword" if x == "keyword" else "# Hashtag",
                index=0 if item.get("mode", "keyword") == "keyword" else 1,
                key=f"m_{i}",
                label_visibility="collapsed",
            )
            searches[i]["mode"] = new_mode

        with c_btn:
            if st.button("✕", key=f"del_{i}", help="Remove"):
                to_delete.append(i)

    for i in reversed(to_delete):
        searches.pop(i)
        st.rerun()

    if st.button("＋  Add search"):
        searches.append({"query": "", "mode": "keyword"})
        st.rerun()

    st.divider()

    if st.button("💾  Save Keywords", type="primary"):
        save_searches_to_file(searches)
        n = len([s for s in searches if s.get("query", "").strip()])
        st.success(f"Saved {n} search(es).")

    # Preview
    valid = [s for s in searches if s.get("query", "").strip()]
    if valid:
        with st.expander(f"Preview — {len(valid)} search(es)"):
            for item in valid:
                preview = format_query_preview(item)
                mode_label = "# hashtag" if item["mode"] == "hashtag" else "🔍 keyword"
                st.markdown(f"- `{preview}` *({mode_label})*")


# ═══════════════════════════════════════════════════════════════════
# TAB 2 — SESSION
# ═══════════════════════════════════════════════════════════════════

with tab_session:
    st.subheader("TikTok Session")

    if is_logged_in():
        mtime = datetime.fromtimestamp(SESSION_FILE.stat().st_mtime)
        st.success(f"✅ Logged in  ·  session saved {mtime.strftime('%Y-%m-%d %H:%M')}")
        if st.button("🗑️  Clear session (log out)"):
            SESSION_FILE.unlink()
            st.rerun()
    else:
        st.warning("No active session found.")
        st.markdown(
            "Click **Open Login Browser**. A Chromium window will open — "
            "log in to TikTok there. The window closes automatically once login is detected."
        )

        if st.button("🔐  Open Login Browser", type="primary",
                     disabled=st.session_state.login_running):
            LOGIN_LOG.unlink(missing_ok=True)
            threading.Thread(
                target=run_to_log,
                args=([sys.executable, str(BASE_DIR / "login.py")], LOGIN_LOG),
                daemon=True,
            ).start()
            st.session_state.login_running = True
            st.rerun()

        if st.session_state.login_running:
            log = read_log(LOGIN_LOG)
            st.code(log or "Starting browser…", language=None)
            if is_logged_in():
                st.session_state.login_running = False
                st.success("Login successful! Go to the Scrape tab.")
                st.rerun()
            elif "[Process exited" in log:
                st.session_state.login_running = False
                st.error("Login ended without saving a session — please try again.")
            else:
                time.sleep(2)
                st.rerun()


# ═══════════════════════════════════════════════════════════════════
# TAB 3 — SCRAPE
# ═══════════════════════════════════════════════════════════════════

with tab_scrape:
    st.subheader("Run Scraper")

    saved_searches = load_searches_from_file()
    n_saved = len([s for s in saved_searches if s.get("query", "").strip()])

    m1, m2 = st.columns(2)
    m1.metric("Searches saved", n_saved)
    m2.metric("Session", "Active ✅" if is_logged_in() else "Missing ⚠️")

    if n_saved == 0:
        st.info("No keywords saved yet. Go to the **Keywords** tab, add your searches, and click **Save Keywords**.")
    elif not is_logged_in():
        st.info("No TikTok session. Go to the **Session** tab to log in first.")
    else:
        st.markdown("**Searches that will run:**")
        for item in saved_searches:
            if item.get("query", "").strip():
                preview = format_query_preview(item)
                mode_label = "# hashtag" if item["mode"] == "hashtag" else "🔍 keyword"
                st.markdown(f"- `{preview}` *({mode_label})*")

        st.divider()

        existing = load_settings_from_file()
        sc1, sc2 = st.columns(2)
        with sc1:
            max_videos = st.number_input(
                "Max videos per search",
                min_value=10, max_value=500, step=10,
                value=int(existing.get("max_videos_per_query", 100)),
                help="Upper limit per search query (max 500).",
            )
        with sc2:
            scroll_rounds = st.number_input(
                "Scroll rounds",
                min_value=1, max_value=20, step=1,
                value=int(existing.get("scroll_rounds", 6)),
                help="More scrolls = more videos loaded per search.",
            )

        st.divider()

        # ── Status indicator ──────────────────────────────────────
        log = read_log(SCRAPE_LOG)

        if st.session_state.scraping:
            st.info(
                "🔄  Scraping in progress — running silently in the background. "
                "**Do not close this browser tab or the Terminal window** until scraping is complete."
            )
        elif st.session_state.scrape_done:
            if "[Process exited with code 0]" in log:
                st.success("✅  Scraping complete.")
            else:
                st.error("❌  Scraper exited with an error — check the log below.")

        col_start, _ = st.columns([2, 5])
        with col_start:
            if st.button(
                "▶️  Start Scraping",
                type="primary",
                disabled=st.session_state.scraping,
                use_container_width=True,
            ):
                save_settings_to_file(int(max_videos), int(scroll_rounds))
                SCRAPE_LOG.unlink(missing_ok=True)
                threading.Thread(
                    target=run_to_log,
                    args=([sys.executable, str(BASE_DIR / "scraper.py")], SCRAPE_LOG),
                    daemon=True,
                ).start()
                st.session_state.scraping    = True
                st.session_state.scrape_done = False
                st.rerun()

        if log:
            st.text_area("Log", value=log, height=280, disabled=True, key="scrape_log_box")

        if st.session_state.scraping:
            if "[Process exited" in log:
                st.session_state.scraping    = False
                st.session_state.scrape_done = True
                st.rerun()
            else:
                time.sleep(1.5)
                st.rerun()

        # ── Cleaner — only shown when scraping is fully done ──────
        st.divider()
        session_dirs = sorted([d for d in RAW_DIR.iterdir() if d.is_dir()], reverse=True)
        has_raw = bool(session_dirs and list(session_dirs[0].glob("*.jsonl")))

        if st.session_state.scraping:
            st.button("🧹  Run Cleaner", disabled=True,
                      help="Cleaner will be available once scraping finishes.")
        elif has_raw:
            if st.session_state.cleaning:
                st.button("🧹  Run Cleaner", disabled=True,
                          help="Cleaning in progress…")
            else:
                if st.button("🧹  Run Cleaner", type="secondary"):
                    CLEAN_LOG.unlink(missing_ok=True)
                    threading.Thread(
                        target=run_to_log,
                        args=([sys.executable, str(BASE_DIR / "cleaner.py")], CLEAN_LOG),
                        daemon=True,
                    ).start()
                    st.session_state.cleaning = True
                    st.rerun()
        else:
            st.caption("No raw files yet — run the scraper first.")

        clog = read_log(CLEAN_LOG)
        if clog:
            st.code(clog, language=None)

        if st.session_state.cleaning:
            if "[Process exited" in clog:
                st.session_state.cleaning = False
                if "[Process exited with code 0]" in clog:
                    st.success("✅  Cleaning done! See the **Results** tab.")
                else:
                    st.error("❌  Cleaner exited with an error — check log above.")
                st.rerun()
            else:
                time.sleep(1.5)
                st.rerun()


# ═══════════════════════════════════════════════════════════════════
# TAB 4 — RESULTS
# ═══════════════════════════════════════════════════════════════════

with tab_results:
    st.subheader("Results")

    csvs = all_csvs()

    if not csvs:
        st.info("No cleaned data yet. Run the scraper and cleaner first.")
    else:
        # ── Run selector ──────────────────────────────────────────
        rc1, rc2 = st.columns([4, 1])
        with rc1:
            run_labels = {p.name: p for p in csvs}
            selected_run = st.selectbox(
                "Select run",
                options=list(run_labels.keys()),
                help="Each run produces a separate CSV file with a timestamp.",
            )
            csv_path = run_labels[selected_run]
        with rc2:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("🗑️  Delete this run", type="secondary"):
                csv_path.unlink(missing_ok=True)
                st.rerun()

        @st.cache_data(ttl=30)
        def _load(p: str) -> pd.DataFrame:
            return pd.read_csv(p)

        df = _load(str(csv_path))

        # ── Filters ───────────────────────────────────────────────
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            query_opts = ["All"] + sorted(df["query"].dropna().unique().tolist())
            sel_query  = st.selectbox("Filter by query", query_opts)
        with fc2:
            min_score = st.slider("Min relevance score", 0.0, 1.0, 0.0, step=0.05)
        with fc3:
            min_views = st.number_input("Min views", min_value=0, value=0, step=500)

        fdf = df.copy()
        if sel_query != "All":
            fdf = fdf[fdf["query"] == sel_query]
        fdf = fdf[fdf["relevance_score"] >= min_score]
        fdf = fdf[fdf["views"] >= min_views]

        # ── Metrics ───────────────────────────────────────────────
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Videos shown",  len(fdf))
        s2.metric("Avg relevance", f"{fdf['relevance_score'].mean():.2f}" if len(fdf) else "—")
        s3.metric("Avg views",     f"{int(fdf['views'].mean()):,}"         if len(fdf) else "—")
        s4.metric("Avg likes",     f"{int(fdf['likes'].mean()):,}"         if len(fdf) else "—")

        # ── Table ─────────────────────────────────────────────────
        show_cols = [c for c in [
            "query", "relevance_score", "video_url", "author_handle",
            "description", "hashtags", "views", "likes", "comments", "shares",
            "created_at", "manual_include", "manual_notes",
        ] if c in fdf.columns]

        st.dataframe(
            fdf[show_cols],
            use_container_width=True,
            height=420,
            column_config={
                "video_url":       st.column_config.LinkColumn("video_url"),
                "relevance_score": st.column_config.ProgressColumn(
                    "relevance_score", min_value=0, max_value=1, format="%.2f"
                ),
                "views": st.column_config.NumberColumn("views", format="%d"),
                "likes": st.column_config.NumberColumn("likes", format="%d"),
            },
        )

        # ── Download ──────────────────────────────────────────────
        csv_bytes = fdf.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
        fname     = f"tiktok_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        st.download_button(
            "⬇️  Download filtered CSV",
            data=csv_bytes, file_name=fname, mime="text/csv",
        )

        # ── Per-query breakdown ───────────────────────────────────
        with st.expander("Videos per query"):
            breakdown = (
                fdf.groupby("query")
                   .agg(
                       count     = ("video_id",        "count"),
                       avg_score = ("relevance_score", "mean"),
                       avg_views = ("views",           "mean"),
                   )
                   .reset_index()
                   .sort_values("count", ascending=False)
            )
            st.dataframe(breakdown, use_container_width=True)
