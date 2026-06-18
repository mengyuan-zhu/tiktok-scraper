"""
cleaner.py — Parse raw JSONL files → normalized CSV with relevance scores.

Run after scraper.py:
    python cleaner.py

Output
------
output/cleaned_data.csv   — one row per video, ready for analysis
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

BASE_DIR = Path(__file__).parent
RAW_DIR  = BASE_DIR / "output" / "raw"
OUT_DIR  = BASE_DIR / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ── field extraction ────────────────────────────────────────────────────────

def _safe(d: dict, *keys, default=""):
    """Safely navigate nested dict keys."""
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k, default)
    return d if d is not None else default


def _hashtags(video: dict) -> str:
    """Extract hashtag names as a comma-separated string."""
    tags = []
    for entry in video.get("textExtra", []):
        name = entry.get("hashtagName", "").strip()
        if name:
            tags.append(f"#{name}")
    # also try challenges field
    for entry in video.get("challenges", []):
        name = entry.get("title", "").strip()
        if name and f"#{name}" not in tags:
            tags.append(f"#{name}")
    return ", ".join(tags)


def _timestamp_to_iso(ts) -> str:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except Exception:
        return ""


def extract_fields(record: dict) -> dict:
    """Flatten one raw JSONL record into a clean flat dict."""
    meta  = {k: record.get(k, "") for k in ("query", "query_type", "keywords", "collected_at")}
    video = record.get("video_data", {})

    author     = video.get("author", {})
    stats      = video.get("stats", {})
    music      = video.get("music", {})
    video_meta = video.get("video", {})

    hashtag_str = _hashtags(video)
    description = _safe(video, "desc")

    return {
        # collection metadata
        "query":          meta["query"],
        "query_type":     meta["query_type"],
        "keywords":       "; ".join(meta["keywords"]) if isinstance(meta["keywords"], list) else meta["keywords"],
        "collected_at":   meta["collected_at"],

        # video identity
        "video_id":       str(_safe(video, "id")),
        "video_url":      f"https://www.tiktok.com/@{_safe(author, 'uniqueId')}/video/{_safe(video, 'id')}",
        "created_at":     _timestamp_to_iso(_safe(video, "createTime")),

        # author
        "author_id":      str(_safe(author, "id")),
        "author_handle":  _safe(author, "uniqueId"),
        "author_name":    _safe(author, "nickname"),

        # content
        "description":    description,
        "hashtags":       hashtag_str,
        "duration_sec":   _safe(video_meta, "duration", default=0),
        "music_title":    _safe(music, "title"),
        "music_author":   _safe(music, "authorName"),

        # engagement
        "likes":          int(_safe(stats, "diggCount",    default=0) or 0),
        "comments":       int(_safe(stats, "commentCount", default=0) or 0),
        "shares":         int(_safe(stats, "shareCount",   default=0) or 0),
        "views":          int(_safe(stats, "playCount",    default=0) or 0),

        # manual review columns (left blank for human filling)
        "manual_include": "",
        "manual_notes":   "",
    }


# ── relevance scoring ───────────────────────────────────────────────────────

def relevance_score(row: dict) -> float:
    """
    Score 0–1: fraction of the search query's terms that appear in the
    video's description or hashtags (case-insensitive).
    Derived from the `query` column — no dependency on the `keywords` column.
    """
    terms = [t.strip().lower() for t in str(row.get("query", "")).split() if t.strip()]
    if not terms:
        return 0.0
    text = (str(row.get("description", "")) + " " + str(row.get("hashtags", ""))).lower()
    hits = sum(1 for t in terms if t in text)
    return round(hits / len(terms), 3)


# ── main ────────────────────────────────────────────────────────────────────

def main():
    # Each scraping run writes into its own timestamped subfolder.
    # Always clean only the latest session to avoid mixing runs.
    session_dirs = sorted(
        [d for d in RAW_DIR.iterdir() if d.is_dir() and d.name != "archive"],
        reverse=True,
    )

    if session_dirs:
        session_dir = session_dirs[0]
        jsonl_files = sorted(session_dir.glob("*.jsonl"))
        print(f"Using latest session: {session_dir.name}")
    else:
        # Fallback: legacy flat files directly in RAW_DIR (before session subfolders)
        jsonl_files = sorted(RAW_DIR.glob("*.jsonl"))
        print("No session subfolders found — using flat raw files (legacy).")

    if not jsonl_files:
        print("No .jsonl files found. Run scraper.py first.")
        return

    print(f"Found {len(jsonl_files)} raw file(s):")
    for f in jsonl_files:
        print(f"  {f.name}")

    rows = []
    for path in jsonl_files:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                    rows.append(extract_fields(record))
                except Exception as e:
                    print(f"  ⚠ skipped a line in {path.name}: {e}")

    if not rows:
        print("No records parsed.")
        return

    df = pd.DataFrame(rows)

    # Deduplicate: same video_id + same query → keep first
    before = len(df)
    df = df.drop_duplicates(subset=["video_id", "query"])
    print(f"\n{before} raw records → {len(df)} after deduplication")

    # Drop redundant single-keyword results.
    # If a combined search (e.g. "AI Woman History") exists in this dataset,
    # any single-keyword record whose keyword is a subset of that combined search
    # is redundant and gets removed.
    # A standalone single keyword (no combined version covers it) is kept.
    combined_kw_sets = [
        set(k.strip().lower() for k in row["keywords"].split(";") if k.strip())
        for _, row in df.iterrows()
        if row.get("query_type") == "combined"
    ]

    if combined_kw_sets:
        def _is_redundant(row):
            if row.get("query_type") != "single":
                return False
            kws = set(k.strip().lower() for k in row["keywords"].split(";") if k.strip())
            return any(kws.issubset(cq) for cq in combined_kw_sets)

        mask    = df.apply(_is_redundant, axis=1)
        dropped = mask.sum()
        if dropped:
            print(f"Dropped {dropped} record(s) from single-keyword searches "
                  f"already covered by combined searches.")
        df = df[~mask].reset_index(drop=True)

    # Relevance score
    df["relevance_score"] = df.apply(relevance_score, axis=1)

    # Sort: by query, then relevance descending, then views descending
    df = df.sort_values(
        ["query", "relevance_score", "views"],
        ascending=[True, False, False],
    ).reset_index(drop=True)

    # Summary
    print("\nRelevance score distribution:")
    bins = [0, 0.25, 0.5, 0.75, 1.0]
    labels = ["0–25%", "25–50%", "50–75%", "75–100%"]
    df["score_bin"] = pd.cut(df["relevance_score"], bins=bins, labels=labels, include_lowest=True)
    print(df["score_bin"].value_counts().sort_index().to_string())
    df = df.drop(columns=["score_bin"])

    print("\nVideos per query:")
    print(df.groupby("query")["video_id"].count().to_string())

    # Save
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUT_DIR / f"cleaned_data_{ts}.csv"
    df = df.drop(columns=["keywords", "query_type"], errors="ignore")
    df.to_csv(out_path, index=False, encoding="utf-8-sig")  # utf-8-sig for Excel compatibility
    print(f"\n✓ Saved {len(df)} rows → {out_path}")
    print("\nColumns in output:")
    for col in df.columns:
        print(f"  {col}")


if __name__ == "__main__":
    main()
