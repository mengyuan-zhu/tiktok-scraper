#!/bin/bash
# ─────────────────────────────────────────────────────────────
# TikTok Scraper — one-click launcher
# Double-click this file to start the web app.
# ─────────────────────────────────────────────────────────────

# Go to the folder containing this script
cd "$(dirname "$0")"

PYTHON=""

# Find a usable Python 3.8+ (prefer Homebrew, fall back to system)
for candidate in python3.12 python3.11 python3.10 python3.9 python3; do
    if command -v "$candidate" &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    echo "❌  Python 3 not found."
    echo "    Install it with:  brew install python@3.12"
    read -p "Press Enter to close…"
    exit 1
fi

echo "Using Python: $($PYTHON --version)"

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo ""
    echo "📦  First run — setting up virtual environment…"
    "$PYTHON" -m venv venv
fi

source venv/bin/activate

# Always sync dependencies (fast if already installed, catches new packages)
echo "📥  Checking dependencies…"
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

# Install Playwright browser if not already present
if [ ! -d "venv/lib/python"*"/site-packages/playwright/driver" ] 2>/dev/null; then
    echo "🎭  Installing Playwright browser…"
    playwright install chromium
else
    playwright install chromium --quiet 2>/dev/null || true
fi

echo "✅  Ready."

echo ""
echo "🚀  Starting TikTok Scraper web app…"
echo "    Opening at http://localhost:8501"
echo "    Press Ctrl+C in this window to stop."
echo ""

streamlit run app.py
