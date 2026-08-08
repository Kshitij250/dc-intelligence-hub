import streamlit as st
import pandas as pd
import sys
import os
import json
import base64
import threading
import time
import re
import difflib
import streamlit.components.v1 as components
from datetime import datetime
from urllib.parse import urlparse
from streamlit_autorefresh import st_autorefresh
from Services.auth_service import require_login, logout, is_authenticated

st.set_page_config(page_title="Data Center News Intelligence", layout="wide")

# 1. Dynamically show Login or Dashboard based on authentication state
if not is_authenticated():
    pg = st.navigation([
        st.Page("Pages/Login.py", title="Login", icon="🔑")
    ], position="hidden")
else:
    pg = st.navigation([
        st.Page("Pages/Company_Analysis.py", title="Company Analysis", icon="📈")
    ])

# 2. Handle JS bridge events BEFORE running the page manager if needed
if "dc_bridge" in st.session_state and st.session_state["dc_bridge"]:
    raw_bridge = st.session_state["dc_bridge"]
    del st.session_state["dc_bridge"]
    try:
        event = json.loads(raw_bridge)
    except Exception:
        event = None
    if event:
        action = event.get("action")
        if action == "logout":
            logout()
            st.rerun()

# 3. Run the active page
pg.run()

# ──────────────────────────────────────────────────────────
# PASTE THIS CHECK RIGHT HERE:
# ──────────────────────────────────────────────────────────
if st.session_state.get("view_mode") == "news_feed":
    st.title("Data Center News Feed")
    # Paste your main article listing or news feed rendering code here!
    # (For example, your call to display latest articles, metrics, etc.)

# Put your article services path setup below if needed globally
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from Services.article_service import (
    get_latest_articles, get_trending_companies,
    IMPACT_HIGH_KEYWORDS as svc_IMPACT_HIGH_KEYWORDS,
    INDIA_KEYWORDS as svc_INDIA_KEYWORDS,
    KNOWN_SOURCES as svc_KNOWN_SOURCES,
    smart_source as svc_smart_source,
)

# ──────────────────────────────────────────────────────────
# LOGO
# ──────────────────────────────────────────────────────────
def get_logo_base64():
    here = os.path.dirname(__file__)
    candidates = [
        os.path.join(here, "..", "assets", "techno_digital_logo.png"),
        os.path.join(here, "assets", "techno_digital_logo.png"),
        r"C:\TDIOS\assets\techno_digital_logo.png",
    ]
    for p in candidates:
        try:
            with open(p, "rb") as f:
                return base64.b64encode(f.read()).decode()
        except Exception:
            continue
    return ""
LOGO_B64 = get_logo_base64()

# ──────────────────────────────────────────────────────────
# BACKGROUND SCRAPER  (FIX #1: singleton via st.cache_resource)
# ──────────────────────────────────────────────────────────
# WHY THIS CHANGED:
# Streamlit re-executes this whole script on every rerun (including every
# st_autorefresh tick). A plain module-level flag like `_scraper_started`
# does NOT reliably survive that re-exec, so the old code was spawning a
# brand new infinite background thread on (almost) every rerun. Over a
# session this leaks dozens of duplicate scraper threads, all hammering
# MySQL at once, which causes write contention and makes reads look stale
# or stuck. `st.cache_resource` is the Streamlit-native way to guarantee a
# function (and the thread it starts) only ever runs ONCE per server
# process, no matter how many times the script reruns or how many browser
# sessions are connected.
@st.cache_resource(show_spinner=False)
def start_background_scraper():
    def run_scraper_background():
        cycle_count = 0
        # NewsData.io free tier is quota-limited (200 req/day). Running its
        # 7 segment queries every 30 min like the primary scraper would blow
        # through that in ~7 hours, so it only runs every 4th cycle here
        # (~every 2 hours). Tune NEWSDATA_EVERY_N_CYCLES if you're on a paid plan.
        NEWSDATA_EVERY_N_CYCLES = 4

        while True:
            # Imported FRESH every cycle (not once when the thread starts).
            # Because this whole function is cached via @st.cache_resource,
            # it only ever runs ONCE per server process — so if the imports
            # below failed just once (e.g. Scraper/news_scraper.py mid-save
            # while editing, or a stray syntax error), this thread would
            # otherwise die permanently and stay dead until the entire
            # Streamlit process is stopped and restarted — a plain script
            # rerun / autosave-triggered reload does NOT bring it back.
            # Re-importing each cycle costs nothing once it's succeeding
            # (Python just reuses the cached module), but means a fixed
            # file gets picked up automatically within ~30s instead of
            # requiring a manual restart.
            try:
                from Scraper.news_scraper import run_scraper
                from Services.newsdata_service import run_newsdata_fetch
            except Exception as e:
                print(f"[scraper-thread] import error, retrying in 30s: {e}")
                time.sleep(30)
                continue

            try:
                print("Running scraper...")
                run_scraper()
                print("Scraper ran successfully")
            except Exception as e:
                print(f"Scraper error: {e}")

            if cycle_count % NEWSDATA_EVERY_N_CYCLES == 0:
                try:
                    print("Running NewsData.io fetch...")
                    run_newsdata_fetch()
                    print("NewsData.io fetch ran successfully")
                except Exception as e:
                    print(f"NewsData.io fetch error: {e}")

            cycle_count += 1
            time.sleep(1800)

    t = threading.Thread(target=run_scraper_background, daemon=True)
    t.start()
    return t

start_background_scraper()

# ──────────────────────────────────────────────────────────
# PAGE CONFIG
# ──────────────────────────────────────────────────────────
st.set_page_config(page_title="DC Intelligence Hub", page_icon="📡",
                   layout="wide", initial_sidebar_state="collapsed")

# FIX #2 (part A): autorefresh interval — kept at 60s for a snappy feel.
# The cache TTL below is now set to LESS than this interval, so every
# autorefresh tick is guaranteed to see a cache miss and pull fresh data
# from MySQL instead of serving a stale cached copy.
AUTOREFRESH_MS = 600_000         # 60 seconds
CACHE_TTL_SECONDS = 500          # must stay < AUTOREFRESH_MS/1000

st_autorefresh(interval=AUTOREFRESH_MS, key="auto_refresh")

st.markdown("""
<style>
#MainMenu, header, footer {visibility:hidden;}
.block-container {padding:0 !important; max-width:100% !important;}
[data-testid="stHeader"] {display:none;}
[data-testid="stAppViewContainer"] {background:#F6F5F2;}
iframe {width:100% !important;}
html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {overflow-x:hidden !important;}
[data-testid="stMain"] {overflow-y:visible !important;}
[data-testid="stAppViewContainer"] > .main {overflow:visible !important;}
.main .block-container {overflow:visible !important;}

/* ── ADD THE NEW RULE HERE ── */
div[data-testid="stTextInput"]:has(input[placeholder="__DC_BRIDGE__"]) {
    position: absolute !important;
    width: 1px !important;
    height: 1px !important;
    padding: 0 !important;
    margin: -1px !important;
    overflow: hidden !important;
    clip: rect(0, 0, 0, 0) !important;
    white-space: nowrap !important;
    border: 0 !important;
}
</style>
""", unsafe_allow_html=True)

# ──────────────────────────────────────────────────────────
# LOGOUT BUTTON (floating pill, overlays the top-right corner)
# ──────────────────────────────────────────────────────────

# ──────────────────────────────────────────────────────────
# MANUAL REFRESH HANDLER
# ──────────────────────────────────────────────────────────
# The "Refresh now" control lives INSIDE the dashboard HTML (in the
# 🛰 Feed Status panel, styled like the other status rows) rather than as
# a separate st.button() above the iframe. A standalone Streamlit widget
# rendered before st.iframe() was what created the empty strip of
# space above the header — Streamlit reserves block-level layout space
# for every widget in source order, and that gap showed up above the
# dashboard before the iframe ever painted. Moving the control inside the
# iframe removes that gap entirely.
#
# The in-dashboard button triggers a real browser reload of the parent
# Streamlit page (window.parent.location.reload()), which forces a full
# script rerun. We additionally read a ?refresh= query param here so a
# rerun explicitly clears the data cache immediately rather than waiting
# for the 50s TTL — giving the button a genuinely instant effect.
if st.query_params.get("refresh") == "1":
    st.cache_data.clear()
    st.query_params.clear()

# ──────────────────────────────────────────────────────────
# CROSS-PAGE TAB ROUTING
# ──────────────────────────────────────────────────────────
# When the Company Analysis page sends the user "back" to a specific tab
# (News / Analytics / Saved) it stashes the intended view in
# st.session_state["requested_view"] before calling st.switch_page(...).
# We pop it here (so it's consumed exactly once and doesn't stick across
# later reruns) and hand it to the dashboard JS below, which opens that
# tab programmatically right after its normal initial render. This reuses
# the exact same switchView()/switchMobView() functions the nav buttons
# already call, so no client-side logic is duplicated.
INITIAL_VIEW = st.session_state.pop("requested_view", "news")
if INITIAL_VIEW not in ("news", "analytics", "bookmarks"):
    INITIAL_VIEW = "news"

# ──────────────────────────────────────────────────────────
# CLASSIFICATION HELPERS
# ──────────────────────────────────────────────────────────
# IMPACT_HIGH / INDIA_KEYWORDS / KNOWN_SOURCES / smart_source() now live
# in Services/article_service.py as the single shared source of truth —
# Company_Analysis.py's header stats are computed from those same
# definitions (via get_dashboard_signal_stats()), so the two pages can
# never quietly drift apart from each other.
IMPACT_HIGH = svc_IMPACT_HIGH_KEYWORDS
IMPACT_MEDIUM = ["million","fund","expand","solar","campus","cloud","data center",
                 "invest","partner","launch","deploy","contract","agreement"]
INDIA_KEYWORDS = svc_INDIA_KEYWORDS
CATEGORY_MAP = {
    "acquisition":"M&A","acquires":"M&A","merger":"M&A",
    "invest":"Investment","fund":"Investment","billion":"Investment","million":"Investment",
    "ai":"AI / GPU","gpu":"AI / GPU","nvidia":"AI / GPU","chip":"AI / GPU",
    "cloud":"Cloud","hyperscale":"Cloud","aws":"Cloud","azure":"Cloud",
    "solar":"Power","power":"Power","renewable":"Power","energy":"Power","mw":"Power",
    "data center":"DC Expansion","campus":"DC Expansion","construction":"DC Expansion","acre":"DC Expansion",
    "cooling":"Cooling","liquid cooling":"Cooling","thermal":"Cooling",
}
KNOWN_SOURCES = svc_KNOWN_SOURCES
smart_source = svc_smart_source

def score_impact(title):
    t = str(title).lower()
    if any(k in t for k in IMPACT_HIGH):   return "H"
    if any(k in t for k in IMPACT_MEDIUM): return "M"
    return "L"

def get_category(title):
    t = str(title).lower()
    for kw, label in CATEGORY_MAP.items():
        if kw in t: return label
    return "General"

def is_india(title, company):
    t = (str(title) + " " + str(company)).lower()
    return any(kw in t for kw in INDIA_KEYWORDS)

def time_ago(ts_str):
    try:
        ts = pd.to_datetime(ts_str)
        now = pd.Timestamp.now(tz=ts.tzinfo)
        diff = int((now - ts).total_seconds() / 60)
        if diff < 1:    return "just now"
        if diff < 60:   return f"{diff}m ago"
        if diff < 1440: return f"{diff//60}h ago"
        return f"{diff//1440}d ago"
    except Exception:
        return str(ts_str)[:10]

def iso_ts(ts_str):
    try:
        ts = pd.to_datetime(ts_str, utc=True)
        return ts.isoformat()
    except Exception:
        return ""

def safe_url(url):
    u = str(url).strip()
    return u if u.lower().startswith(("http://","https://")) else ""

# ──────────────────────────────────────────────────────────
# DEDUP — same wire story via different aggregator sources
# ──────────────────────────────────────────────────────────
# The scraper + NewsData.io both pull from many outlets, and syndicated
# stories (press releases, wire copy) get republished near-verbatim by
# multiple aggregator sites (e.g. "Morgan Stanley Q2 Earnings Call
# Highlights" showing up from both Zolmax and Daily Political). Those are
# different source_url values, so article_exists() in article_service.py
# never catches them at insert time. We dedup here at render time instead
# so it also cleans up anything already sitting in the DB.
_TITLE_NOISE_RE = re.compile(r"[^a-z0-9\s]")
_BOILERPLATE_SUFFIX_RE = re.compile(
    r"\s*[-|–—]\s*(zolmax|daily political|business wire|globenewswire|pr newswire|"
    r"benzinga|marketwatch|yahoo finance|seeking alpha)\s*$"
)

def normalize_title(title: str) -> str:
    t = str(title).strip().lower()
    t = _BOILERPLATE_SUFFIX_RE.sub("", t)
    t = _TITLE_NOISE_RE.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def _title_bucket_key(norm_title: str) -> str:
    """First few significant words — groups likely-duplicate titles
    together so we only run the (more expensive) fuzzy comparison
    against a small bucket instead of every article seen so far."""
    words = norm_title.split()
    return " ".join(words[:4])

def dedup_articles(rows: list[dict]) -> list[dict]:
    """
    rows: list of dicts each containing at least 'title'. Assumes rows
    are already ordered newest-first (matches the SQL ORDER BY scraped_at
    DESC), so the first occurrence kept for any duplicate cluster is the
    most recently scraped instance.
    Returns a new list with near-duplicate titles collapsed to one entry.
    """
    buckets: dict[str, list[str]] = {}
    kept = []
    for row in rows:
        norm = normalize_title(row["title"])
        if not norm:
            kept.append(row)
            continue
        key = _title_bucket_key(norm)
        bucket = buckets.setdefault(key, [])
        is_dupe = any(
            difflib.SequenceMatcher(None, norm, seen).ratio() >= 0.90
            for seen in bucket
        )
        if is_dupe:
            continue
        bucket.append(norm)
        kept.append(row)
    return kept

# ──────────────────────────────────────────────────────────
# LOAD + TRANSFORM  (FIX #2, part B: TTL < autorefresh interval)
# ──────────────────────────────────────────────────────────
@st.cache_data(ttl=CACHE_TTL_SECONDS)
def load_and_transform():
    df = get_latest_articles()
    if df is None or len(df) == 0:
        return None, None
    raw_rows = [row._asdict() for row in df.itertuples(index=False)]
    raw_rows = [r for r in raw_rows if str(r.get("title","")).strip()]
    raw_rows = dedup_articles(raw_rows)  # collapse same story republished across sources

    articles = []
    for i, r in enumerate(raw_rows, start=1):
        title = str(r.get("title","")).strip()
        company = str(r.get("company_name","")).strip()
        url     = safe_url(r.get("source_url",""))
        src     = smart_source(r.get("source_name",""), url)
        if company.lower() in ("","unknown","nan","none"):
            company = src
        summary = str(r.get("summary","")).strip() or title
        articles.append({
            "id": i,
            "imp": score_impact(title),
            "cat": get_category(title),
            "reg": "India" if is_india(title, company) else "Global",
            "title": title, "sum": summary, "src": src,
            "time": time_ago(r.get("scraped_at","")),
            "ts": iso_ts(r.get("scraped_at","")),
            "img": safe_url(r.get("image_url","")),
            "co": company, "url": url,
        })
    return articles, json.dumps(articles, ensure_ascii=False)

result = load_and_transform()
if result[0] is None:
    st.warning("No articles available yet. The scraper may still be running.")
    st.stop()

articles, articles_json = result

# ──────────────────────────────────────────────────────────
# DASHBOARD HTML — FULL MOBILE + DESKTOP
# ──────────────────────────────────────────────────────────
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DC Intelligence Hub</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Sora:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --ink:#0C1A26;--ink2:#1E2F3D;--yellow:#FFB300;--yellow-lt:#FFC940;--yellow-dk:#D49200;
  --page:#F6F5F2;--card:#FFFFFF;--card2:#FAFAF8;--panel:#F2F1EE;
  --t1:#0C1A26;--t2:#3A4D5C;--t3:#6B7E8D;--t4:#9AAAB6;
  --b1:#E4E2DC;--b2:#D0CEC7;
  --red:#8B2A1A;--red-bg:#FBF1EE;--red-bd:#DFBDB4;
  --amber:#7A5200;--amber-bg:#FBF7ED;--amber-bd:#D9C98A;
  --sage:#2E5C45;--sage-bg:#EDF4F0;--sage-bd:#A8CABB;
  --s1:0 1px 3px rgba(12,26,38,.06);--s2:0 4px 16px rgba(12,26,38,.09);--s3:0 12px 36px rgba(12,26,38,.13);
  --nav-h:60px;
}
html,body{height:100%}
body{font-family:'Inter',sans-serif;background:var(--page);color:var(--t1);-webkit-font-smoothing:antialiased;overflow-x:hidden}

/* ═══════════════════════════════════════════════
   DESKTOP LAYOUT
═══════════════════════════════════════════════ */
body.desktop{display:flex;flex-direction:column}
body.desktop .page-shell{display:grid;grid-template-columns:1fr 310px}
body.desktop .feed-col{border-right:1px solid var(--b1)}
body.desktop .sidebar-desktop{background:var(--card2);border-left:1px solid var(--b1);display:flex;flex-direction:column}
body.desktop .bottom-nav-mobile{display:none}
body.desktop .mob-header{display:none}
body.desktop .mob-stats{display:none}

/* ═══════════════════════════════════════════════
   MOBILE LAYOUT
═══════════════════════════════════════════════ */
body.mobile{min-height:100vh;display:flex;flex-direction:column;background:#F6F5F2}
body.mobile .desktop-ticker{display:none}
body.mobile .desktop-header{display:none}
body.mobile .desktop-signal{display:none}
body.mobile .page-shell{flex:1;display:flex;flex-direction:column;overflow:hidden}
body.mobile .feed-col{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;padding-bottom:var(--nav-h)}
body.mobile .sidebar-desktop{display:none}

/* ═══════════════════════════════════════════════
   DESKTOP — TICKER
═══════════════════════════════════════════════ */
.desktop-ticker{height:30px;background:var(--ink);display:flex;align-items:center;overflow:hidden;position:relative;z-index:400;flex-shrink:0}
.ticker-lbl{background:var(--yellow);color:var(--ink);font-family:'JetBrains Mono',monospace;font-size:8.5px;font-weight:600;letter-spacing:.14em;height:100%;display:flex;align-items:center;padding:0 18px 0 14px;flex-shrink:0;clip-path:polygon(0 0,calc(100% - 10px) 0,100% 50%,calc(100% - 10px) 100%,0 100%);text-transform:uppercase;gap:6px}
.ticker-railwrap{flex:1;height:100%;overflow:hidden;display:flex;align-items:center}
.tk-dot{width:5px;height:5px;background:var(--ink);border-radius:50%;animation:pulse 1.2s ease infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.2}}
.ticker-rail{display:flex;animation:rail 80s linear infinite;white-space:nowrap;align-items:center}
.ticker-rail:hover{animation-play-state:paused}
.ti{font-family:'JetBrains Mono',monospace;font-size:10.5px;color:rgba(255,255,255,.62);padding:0 30px;border-right:1px solid rgba(255,255,255,.07);display:flex;align-items:center;gap:10px}
.ti b{color:rgba(255,255,255,.85);font-weight:500}
.ti-badge{font-size:7.5px;font-weight:700;padding:2px 7px;border-radius:3px;letter-spacing:.07em;font-family:'JetBrains Mono',monospace}
.ti-H{background:rgba(139,42,26,.3);color:#E8A090;border:1px solid rgba(139,42,26,.45)}
.ti-M{background:rgba(122,82,0,.28);color:#D4BE70;border:1px solid rgba(122,82,0,.42)}
.ti-L{background:rgba(46,92,69,.28);color:#8FCAB0;border:1px solid rgba(46,92,69,.42)}
@keyframes rail{0%{transform:translateX(0)}100%{transform:translateX(-50%)}}

/* ═══════════════════════════════════════════════
   DESKTOP — HEADER
═══════════════════════════════════════════════ */
.desktop-header{background:var(--ink);height:56px;display:flex;align-items:center;justify-content:space-between;padding:0 24px;z-index:300;border-bottom:1px solid rgba(255,255,255,.06);flex-shrink:0}
.brand{display:flex;align-items:center;gap:16px}
.brand-logo{background:transparent;border-radius:0;padding:0;line-height:1;display:flex;align-items:center;font-size:14px;font-weight:800;color:var(--ink)}
.brand-logo img{height:85px;width:auto;display:block}
.brand-logo.fallback{background:var(--yellow);padding:7px 10px;border-radius:6px}
.brand-sep{width:1px;height:28px;background:rgba(255,255,255,.12)}
.brand-title{font-family:'Sora',sans-serif;font-size:13px;font-weight:700;color:#fff;line-height:1}
.brand-sub{font-size:9px;color:rgba(255,255,255,.35);margin-top:3px;letter-spacing:.1em;text-transform:uppercase}
.hdr-nav{display:flex;align-items:center;gap:2px}
.nav-btn{font-family:'Inter',sans-serif;font-size:12px;font-weight:500;color:rgba(255,255,255,.45);background:transparent;border:none;padding:6px 14px;border-radius:6px;cursor:pointer;transition:all .18s;display:flex;align-items:center;gap:6px;position:relative}
.nav-btn:hover{color:rgba(255,255,255,.8);background:rgba(255,255,255,.06)}
.nav-btn.active{color:#fff;background:rgba(255,255,255,.1)}
.nb-badge{position:absolute;top:3px;right:8px;background:var(--yellow);color:var(--ink);font-size:8px;font-weight:700;min-width:14px;height:14px;border-radius:7px;display:none;align-items:center;justify-content:center;font-family:'JetBrains Mono',monospace;padding:0 3px}
.hdr-right{display:flex;align-items:center;gap:12px}
.live-chip{display:flex;align-items:center;gap:7px;background:rgba(46,92,69,.22);border:1px solid rgba(46,92,69,.45);border-radius:20px;padding:5px 13px;font-family:'JetBrains Mono',monospace;font-size:9.5px;font-weight:600;color:#8FCAB0;letter-spacing:.08em}
.logout-btn{display:flex;align-items:center;gap:6px;background:rgba(139,42,26,.18);border:1px solid rgba(139,42,26,.45);border-radius:20px;padding:6px 13px;font-family:'Inter',sans-serif;font-size:10.5px;font-weight:600;color:#E8A090;cursor:pointer;transition:all .18s}
.logout-btn:hover{background:rgba(139,42,26,.32);border-color:rgba(139,42,26,.7);color:#FDE8E2}
.live-dot{width:6px;height:6px;background:#5ABF8A;border-radius:50%;animation:livepulse 1.8s ease infinite}
@keyframes livepulse{0%,100%{box-shadow:0 0 0 0 rgba(90,191,138,.5)}60%{box-shadow:0 0 0 5px rgba(90,191,138,0)}}
.hdr-time{font-family:'JetBrains Mono',monospace;font-size:9px;color:rgba(255,255,255,.3);text-align:right;line-height:1.7}

/* ═══════════════════════════════════════════════
   DESKTOP — SIGNAL BOARD
═══════════════════════════════════════════════ */
.desktop-signal{background:var(--ink2);border-bottom:1px solid rgba(255,255,255,.06);padding:0 24px;height:46px;display:flex;align-items:center;overflow-x:auto;flex-shrink:0}
.desktop-signal::-webkit-scrollbar{display:none}
.sig-chip{display:flex;align-items:center;gap:10px;padding:0 20px;border-right:1px solid rgba(255,255,255,.06);flex-shrink:0;height:100%}
.sig-chip:first-child{padding-left:0}
.sig-icon{font-size:14px;opacity:.8}
.sig-val{font-family:'JetBrains Mono',monospace;font-size:15px;font-weight:600;color:#fff;line-height:1}
.sig-lbl{font-size:9px;color:rgba(255,255,255,.35);margin-top:2px;letter-spacing:.06em;text-transform:uppercase}
.sig-delta{font-family:'JetBrains Mono',monospace;font-size:9px;margin-top:2px}
.sig-up{color:#8FCAB0}.sig-warn{color:#E8A090}.sig-neu{color:rgba(255,255,255,.4)}

/* ── COMPANY ANALYSIS ENTRY POINT (desktop signal bar) ── */
.sig-spacer{flex:1}
.sig-analysis-btn{display:flex;align-items:center;gap:10px;padding:6px 16px;border-radius:9px;border:1.5px solid rgba(139,124,224,.55);background:rgba(124,111,224,.14);cursor:pointer;transition:all .18s;flex-shrink:0;margin-left:auto}
.sig-analysis-btn:hover{background:rgba(124,111,224,.24);border-color:rgba(139,124,224,.85)}
.sig-analysis-ico{width:26px;height:26px;border-radius:6px;background:rgba(124,111,224,.3);display:flex;align-items:center;justify-content:center;font-size:13px;flex-shrink:0}
.sig-analysis-txt{display:flex;flex-direction:column;line-height:1.25}
.sig-analysis-t{font-family:'Sora',sans-serif;font-size:11.5px;font-weight:700;color:#E4DFFA;display:flex;align-items:center;gap:5px}
.sig-analysis-s{font-size:9px;color:rgba(228,223,250,.55)}

/* ── COMPANY ANALYSIS ENTRY POINT (mobile stats ribbon) ── */
.mob-stat-analysis{background:rgba(124,111,224,.22);border-left:1px solid rgba(124,111,224,.4)}
.mob-stat-analysis .mob-stat-val{color:#C9BFF7}
.mob-stat-analysis .mob-stat-lbl{color:#E4DFFA}

/* ═══════════════════════════════════════════════
   MOBILE — TOP HEADER
═══════════════════════════════════════════════ */
.mob-header{background:var(--ink);padding:0 16px;height:52px;display:flex;align-items:center;justify-content:space-between;flex-shrink:0;z-index:300;position:sticky;top:0}
.mob-brand{display:flex;align-items:center;gap:10px}
.mob-logo-wrap{display:flex;align-items:center}
.mob-logo-wrap img{height:32px;width:auto;display:block}
.mob-logo-fb{background:var(--yellow);color:var(--ink);font-size:12px;font-weight:800;padding:5px 8px;border-radius:5px}
.mob-brand-name{font-family:'Sora',sans-serif;font-size:13px;font-weight:700;color:#fff;line-height:1.2}
.mob-brand-sub{font-size:9px;color:rgba(255,255,255,.4);line-height:1}
.mob-header-right{display:flex;align-items:center;gap:10px}
.mob-icon-btn{width:34px;height:34px;border-radius:50%;background:rgba(255,255,255,.08);border:none;color:rgba(255,255,255,.7);font-size:15px;display:flex;align-items:center;justify-content:center;cursor:pointer;transition:all .18s}
.mob-icon-btn:hover{background:rgba(255,255,255,.14)}
.mob-live-pill{display:flex;align-items:center;gap:5px;background:rgba(46,92,69,.28);border:1px solid rgba(46,92,69,.5);border-radius:12px;padding:4px 10px;font-family:'JetBrains Mono',monospace;font-size:8.5px;font-weight:700;color:#8FCAB0;letter-spacing:.08em}
.mob-live-dot{width:5px;height:5px;background:#5ABF8A;border-radius:50%;animation:livepulse 1.8s ease infinite}

/* ═══════════════════════════════════════════════
   MOBILE — STATS RIBBON
═══════════════════════════════════════════════ */
.mob-stats{background:var(--ink2);display:flex;overflow-x:auto;-webkit-overflow-scrolling:touch;flex-shrink:0;border-bottom:1px solid rgba(255,255,255,.06)}
.mob-stats::-webkit-scrollbar{display:none}
.mob-stat{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:10px 18px;border-right:1px solid rgba(255,255,255,.06);min-width:80px;cursor:pointer}
.mob-stat:last-child{border-right:none}
.mob-stat-val{font-family:'JetBrains Mono',monospace;font-size:18px;font-weight:700;color:#fff;line-height:1}
.mob-stat-lbl{font-size:8.5px;color:rgba(255,255,255,.4);text-transform:uppercase;letter-spacing:.07em;margin-top:3px;text-align:center;line-height:1.3}
.mob-stat.active .mob-stat-val{color:var(--yellow)}
.mob-stat.active .mob-stat-lbl{color:var(--yellow-lt)}

/* ═══════════════════════════════════════════════
   MOBILE — BOTTOM NAV (5 tabs)
═══════════════════════════════════════════════ */
.bottom-nav-mobile{display:none;position:fixed;bottom:0;left:0;right:0;height:var(--nav-h);background:#fff;border-top:1px solid var(--b1);z-index:500;justify-content:space-around;align-items:center;box-shadow:0 -2px 12px rgba(12,26,38,.08)}
body.mobile .bottom-nav-mobile{display:flex}
.bn-item{flex:1;background:transparent;border:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;cursor:pointer;padding:6px 0;position:relative;color:var(--t4);transition:color .18s}
.bn-item.active{color:var(--ink)}
.bn-ico{font-size:20px;line-height:1}
.bn-lbl{font-size:9.5px;font-weight:600;font-family:'Inter',sans-serif;letter-spacing:.02em}
.bn-badge-dot{position:absolute;top:6px;right:50%;margin-right:-18px;width:7px;height:7px;background:var(--yellow);border-radius:50%;display:none;border:1.5px solid #fff}

/* ═══════════════════════════════════════════════
   FEATURED CARD (shared)
═══════════════════════════════════════════════ */
.featured-wrap{padding:14px 16px 10px}
.featured-label{display:flex;align-items:center;gap:8px;margin-bottom:10px;font-family:'Sora',sans-serif;font-size:8.5px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--t3)}
.feat-label-line{flex:1;height:1px;background:var(--b1)}
.featured-card{background:var(--ink);border-radius:14px;overflow:hidden;position:relative;min-height:220px;display:flex;flex-direction:column;justify-content:flex-end;cursor:pointer;transition:transform .2s;box-shadow:var(--s2)}
.featured-card:hover{transform:translateY(-2px);box-shadow:var(--s3)}
.feat-bg{position:absolute;inset:0;z-index:0;background-size:cover;background-position:center}
.feat-bg img{width:100%;height:100%;object-fit:cover;display:block}
.feat-overlay{position:absolute;inset:0;z-index:1;background:linear-gradient(0deg,rgba(12,26,38,.96) 0%,rgba(12,26,38,.65) 50%,rgba(12,26,38,.15) 100%)}
.feat-body{position:relative;z-index:2;padding:18px 18px 16px}
.feat-badges{display:flex;align-items:center;gap:7px;margin-bottom:10px;flex-wrap:wrap}
.feat-badge-break{display:inline-flex;align-items:center;gap:5px;background:#8B2A1A;color:#FDE8E2;font-family:'JetBrains Mono',monospace;font-size:8px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;padding:3px 9px;border-radius:3px}
.feat-badge-dot{width:5px;height:5px;background:#FDE8E2;border-radius:50%;animation:pulse .9s infinite}
.feat-badge-imp{font-family:'JetBrains Mono',monospace;font-size:8px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;padding:3px 9px;border-radius:3px;border:1px solid}
.feat-badge-imp.H{color:#E8A090;border-color:rgba(139,42,26,.5);background:rgba(139,42,26,.2)}
.feat-badge-imp.M{color:#D4BE70;border-color:rgba(122,82,0,.5);background:rgba(122,82,0,.18)}
.feat-badge-imp.L{color:#8FCAB0;border-color:rgba(46,92,69,.5);background:rgba(46,92,69,.18)}
.feat-badge-cat{font-size:8.5px;font-weight:600;color:rgba(255,255,255,.6);background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.15);padding:3px 9px;border-radius:3px;letter-spacing:.03em}
.feat-title{font-family:'Sora',sans-serif;font-size:17px;font-weight:700;color:#fff;line-height:1.36;margin-bottom:10px;letter-spacing:-.02em}
.feat-sum{font-size:12px;color:rgba(255,255,255,.55);line-height:1.6;margin-bottom:10px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.feat-meta{display:flex;align-items:center;gap:10px;font-family:'JetBrains Mono',monospace;font-size:9.5px;color:rgba(255,255,255,.4);flex-wrap:wrap;margin-bottom:12px}
.feat-src{color:var(--yellow-lt);font-weight:500}
.feat-actions{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.feat-read{display:inline-flex;align-items:center;gap:6px;background:var(--yellow);color:var(--ink);font-size:12px;font-weight:700;padding:8px 16px;border-radius:8px;border:none;cursor:pointer;transition:all .18s;font-family:'Inter',sans-serif}
.feat-read:hover{background:var(--yellow-lt)}
.feat-save{display:inline-flex;align-items:center;gap:5px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.18);color:rgba(255,255,255,.65);font-size:12px;font-weight:600;padding:8px 12px;border-radius:8px;cursor:pointer;transition:all .18s;font-family:'Inter',sans-serif}
.feat-save:hover{background:rgba(255,255,255,.14);color:#fff}
.feat-dots{display:flex;gap:5px;align-items:center;margin-left:auto}
.feat-dot{width:18px;height:2.5px;background:rgba(255,255,255,.22);border-radius:2px;cursor:pointer;transition:all .3s}
.feat-dot.on{background:var(--yellow);width:28px}
.feat-arrow{position:absolute;top:50%;transform:translateY(-50%);z-index:3;width:28px;height:28px;border-radius:50%;background:rgba(0,0,0,.28);border:1px solid rgba(255,255,255,.14);color:rgba(255,255,255,.7);display:flex;align-items:center;justify-content:center;cursor:pointer;font-size:12px;transition:all .18s}
.feat-arrow:hover{background:var(--yellow);color:var(--ink);border-color:var(--yellow)}
#feat-prev{left:10px}#feat-next{right:10px}

/* ═══════════════════════════════════════════════
   FILTER BAR (mobile-optimised)
═══════════════════════════════════════════════ */
.feed-bar{background:var(--card);border-bottom:1px solid var(--b1);padding:10px 16px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;box-shadow:var(--s1);position:sticky;top:0;z-index:200}
body.mobile .feed-bar{top:0;position:relative}
.search-box{flex:1 1 100%;position:relative;order:0;min-width:0}
.search-box svg{position:absolute;left:11px;top:50%;transform:translateY(-50%);width:14px;height:14px;color:var(--t3)}
.search-inp{width:100%;background:var(--panel);border:1.5px solid var(--b1);border-radius:8px;padding:8px 12px 8px 33px;font-size:13px;color:var(--t1);font-family:'Inter',sans-serif;transition:all .18s}
.search-inp::placeholder{color:var(--t4)}
.search-inp:focus{outline:none;border-color:var(--ink);background:#fff;box-shadow:0 0 0 3px rgba(12,26,38,.07)}
/* Time filter row */
.filter-row-1{display:flex;gap:6px;align-items:center;flex:1 1 100%;order:1;flex-wrap:wrap}
.period-seg{display:flex;background:var(--panel);border:1.5px solid var(--b2);border-radius:8px;overflow:hidden;flex-shrink:0}
.pseg{padding:6px 12px;font-size:10px;font-weight:700;border:none;background:transparent;color:var(--t3);cursor:pointer;transition:all .15s;font-family:'Inter',sans-serif;letter-spacing:.02em}
.pseg.on{background:var(--ink);color:#fff}
.region-seg{display:flex;background:var(--panel);border:1.5px solid var(--b2);border-radius:8px;overflow:hidden;flex-shrink:0}
.rseg{padding:6px 11px;font-size:10px;font-weight:700;border:none;background:transparent;color:var(--t3);cursor:pointer;transition:all .15s;font-family:'Inter',sans-serif}
.rseg.on{background:var(--ink);color:#fff}
.sort-sel{font-size:10.5px;font-weight:600;background:var(--panel);border:1.5px solid var(--b2);border-radius:8px;color:var(--t2);padding:6px 10px;cursor:pointer;flex-shrink:0;font-family:'Inter',sans-serif}
.sort-sel:focus{outline:none}
/* Category pills row */
.cat-pills{display:flex;gap:5px;flex:1 1 100%;order:2;overflow-x:auto;-webkit-overflow-scrolling:touch;padding-bottom:1px}
.cat-pills::-webkit-scrollbar{display:none}
.cpill{white-space:nowrap;font-size:10px;font-weight:600;padding:5px 13px;border-radius:20px;border:1.5px solid var(--b2);background:transparent;color:var(--t3);cursor:pointer;transition:all .15s;font-family:'Inter',sans-serif}
.cpill:hover{border-color:var(--ink);color:var(--t1)}
.cpill.on{background:var(--ink);border-color:var(--ink);color:#fff}

/* ═══════════════════════════════════════════════
   SECTION HEADER
═══════════════════════════════════════════════ */
.sec-hd{display:flex;align-items:center;gap:10px;padding:14px 16px 8px}
.sec-line{flex:1;height:1px;background:var(--b1)}
.sec-txt{font-family:'Sora',sans-serif;font-size:9px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--t3);display:flex;align-items:center;gap:7px;white-space:nowrap}
.sec-pip{width:3px;height:13px;background:var(--yellow);border-radius:2px;flex-shrink:0}
.sec-count{background:var(--panel);border:1px solid var(--b1);border-radius:20px;padding:1px 8px;font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--t3)}

/* ═══════════════════════════════════════════════
   NEWS CARDS — MOBILE: thumbnail-left horizontal card
═══════════════════════════════════════════════ */
.news-list{padding:0 12px 16px;display:flex;flex-direction:column;gap:10px}
body.desktop .news-list{padding:0 20px 24px;gap:8px}

.nc{background:var(--card);border:1px solid var(--b1);border-radius:12px;display:flex;align-items:stretch;overflow:hidden;cursor:pointer;transition:all .2s;box-shadow:var(--s1)}
.nc:hover{border-color:var(--b2);box-shadow:var(--s2);transform:translateY(-1px)}
.nc-strip{width:3px;flex-shrink:0}
.nc-strip.H{background:var(--red)}.nc-strip.M{background:var(--amber)}.nc-strip.L{background:var(--sage)}

/* MOBILE card = horizontal thumb + text side by side */
body.mobile .nc{flex-direction:row;min-height:100px}
body.mobile .nc-thumb{width:90px;height:auto;min-height:90px;flex-shrink:0;margin:10px 0 10px 10px;border-radius:8px;overflow:hidden;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;position:relative;align-self:center}
body.mobile .nc-thumb img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
body.mobile .nc-thumb svg{position:absolute;inset:0;width:100%;height:100%}
body.mobile .nc-body{flex:1;padding:10px 10px 10px 10px;display:flex;flex-direction:column;justify-content:space-between;min-width:0}
body.mobile .nc-title{font-family:'Sora',sans-serif;font-size:13px;font-weight:600;color:var(--t1);line-height:1.38;margin-bottom:5px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
body.mobile .nc-sum{font-size:11.5px;color:var(--t2);line-height:1.55;margin-bottom:6px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
body.mobile .nc-right{display:flex;align-items:center;justify-content:space-between;padding:8px 10px 10px 10px;border-top:1px solid var(--panel)}
body.mobile .nc-meta-row{display:flex;align-items:center;gap:5px;flex-wrap:wrap}

/* DESKTOP card = classic left-strip + thumb + body + right */
body.desktop .nc-thumb{width:110px;height:82px;flex-shrink:0;margin:13px 0 13px 13px;border-radius:7px;overflow:hidden;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;position:relative}
body.desktop .nc-thumb img{width:100%;height:100%;object-fit:cover;position:absolute;inset:0}
body.desktop .nc-thumb svg{width:100%;height:100%;position:absolute;inset:0}
body.desktop .nc-body{flex:1;padding:13px 14px;display:flex;flex-direction:column;justify-content:center;min-width:0}
body.desktop .nc-right{padding:13px 13px 13px 8px;display:flex;flex-direction:column;align-items:flex-end;justify-content:space-between;flex-shrink:0;min-width:86px}

.nc-top{display:flex;align-items:center;gap:6px;margin-bottom:6px;flex-wrap:wrap}
.nc-cat{font-size:8px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;padding:2px 8px;border-radius:20px;border:1px solid;white-space:nowrap}
.nc-cat.exp{background:#F2F0F9;color:#4B4480;border-color:#CCC8E8}
.nc-cat.ai{background:#F4F0F9;color:#5C3D7A;border-color:#D4C4E8}
.nc-cat.cloud{background:#EEF4F5;color:#2A5C6A;border-color:#AACCD4}
.nc-cat.power{background:#F8F1EB;color:#6A3D18;border-color:#DEC0A0}
.nc-cat.cool{background:#EDF4F0;color:#285C42;border-color:#A8CABB}
.nc-cat.inv{background:#F8F5EB;color:#6A5618;border-color:#DDD09A}
.nc-cat.gen{background:#F2F2F0;color:#484840;border-color:#D0D0C8}
.nc-cat.ma{background:#F8EEEE;color:#5C2828;border-color:#D8B4B4}
.nc-reg{font-size:8px;font-weight:600;letter-spacing:.04em;padding:2px 8px;border-radius:20px;border:1px solid}
.nc-reg.IN{background:#FBF7ED;color:#7A5200;border-color:#D9C98A}
.nc-reg.GL{background:#EEF2F4;color:#2A3D4C;border-color:#C0CDD6}
body.desktop .nc-title{font-family:'Sora',sans-serif;font-size:13.5px;font-weight:600;color:var(--t1);line-height:1.42;margin-bottom:7px;transition:color .18s}
body.desktop .nc:hover .nc-title{color:var(--ink)}
body.desktop .nc-sum{font-size:12px;color:var(--t2);line-height:1.6;margin-bottom:8px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.nc-meta{display:flex;align-items:center;gap:8px;font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--t4);flex-wrap:wrap}
.nc-src{color:var(--ink2);font-weight:500}
.imp-badge{font-family:'JetBrains Mono',monospace;font-size:8px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;padding:3px 8px;border-radius:20px;border:1px solid;white-space:nowrap}
.imp-badge.H{background:var(--red-bg);color:var(--red);border-color:var(--red-bd)}
.imp-badge.M{background:var(--amber-bg);color:var(--amber);border-color:var(--amber-bd)}
.imp-badge.L{background:var(--sage-bg);color:var(--sage);border-color:var(--sage-bd)}
.nc-btns{display:flex;gap:5px;align-items:center}
.btn-read{font-size:10px;font-weight:700;color:var(--ink);background:rgba(12,26,38,.07);border:none;padding:5px 10px;border-radius:6px;cursor:pointer;transition:all .15s;font-family:'Inter',sans-serif}
.btn-read:hover{background:var(--ink);color:#fff}
.btn-bk{width:28px;height:28px;border-radius:6px;border:1px solid var(--b2);background:transparent;display:flex;align-items:center;justify-content:center;cursor:pointer;font-size:12px;color:var(--t3);transition:all .15s}
.btn-bk:hover,.btn-bk.saved{border-color:var(--yellow);background:rgba(255,179,0,.1);color:var(--yellow-dk)}

/* ═══════════════════════════════════════════════
   PAGINATION
═══════════════════════════════════════════════ */
.pag{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-top:1px solid var(--b1);background:var(--card);flex-wrap:wrap;gap:8px;margin-bottom:4px}
body.desktop .pag{padding:14px 20px}
.pag-info{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--t4)}
.pag-nums{display:flex;gap:4px;align-items:center;flex-wrap:wrap}
.pag-n{min-width:34px;height:34px;border-radius:7px;border:1px solid var(--b1);background:transparent;color:var(--t2);font-size:11px;font-weight:600;cursor:pointer;transition:all .15s;display:inline-flex;align-items:center;justify-content:center;padding:0 7px;font-family:'JetBrains Mono',monospace}
.pag-n:hover{border-color:var(--ink);color:var(--ink)}
.pag-n.on{background:var(--ink);border-color:var(--ink);color:#fff}
.pag-arrow{height:34px;padding:0 12px;border-radius:7px;border:1px solid var(--b1);background:transparent;color:var(--t2);font-size:11px;font-weight:700;cursor:pointer;transition:all .15s;display:inline-flex;align-items:center;gap:5px;font-family:'Inter',sans-serif}
.pag-arrow:hover:not([disabled]){border-color:var(--ink);color:var(--ink);background:rgba(12,26,38,.05)}
.pag-arrow[disabled]{opacity:.25;cursor:not-allowed}

/* ═══════════════════════════════════════════════
   DESKTOP SIDEBAR
═══════════════════════════════════════════════ */
.sb{border-bottom:1px solid var(--b1);padding:18px}
.sb:last-child{border-bottom:none;padding-bottom:30px}
.sb-title{font-family:'Sora',sans-serif;font-size:9px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--ink);margin-bottom:14px;padding-bottom:9px;border-bottom:2px solid var(--yellow);display:flex;align-items:center;gap:7px}
.co-row{display:flex;align-items:center;gap:9px;padding:6px 7px;border-radius:7px;cursor:pointer;transition:background .14s}
.co-row:hover{background:var(--panel)}
.co-rank{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--t4);width:15px;text-align:center;font-weight:600;flex-shrink:0}
.co-avatar{width:26px;height:26px;border-radius:6px;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;font-size:12px;flex-shrink:0;overflow:hidden}
.co-info{flex:1;min-width:0}
.co-name{font-size:12px;font-weight:600;color:var(--t1);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.co-bar-bg{height:2px;background:var(--b1);border-radius:2px;margin-top:4px}
.co-bar{height:2px;border-radius:2px;background:var(--ink);opacity:.4;transition:width .5s ease}
.co-n{font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:600;color:var(--t2);width:18px;text-align:right;flex-shrink:0}
.co-row.active-src{background:rgba(255,179,0,.16);border:1px solid rgba(255,179,0,.35)}
.co-row.clear-src{cursor:pointer;color:var(--t3);font-size:11px;font-weight:600;padding:6px 7px}
.co-row.clear-src:hover{color:var(--t1)}
.mm-item.active-src{background:rgba(255,179,0,.16)}
.mkt-row{display:flex;justify-content:space-between;align-items:center;padding:7px 0;border-bottom:1px solid var(--panel);font-size:11.5px}
.mkt-row:last-child{border-bottom:none}
.mkt-k{color:var(--t2);font-weight:500;display:flex;align-items:center;gap:7px}
.mkt-ico{font-size:13px}
.mkt-v{font-family:'JetBrains Mono',monospace;font-size:11px;font-weight:600}
.mkt-v.pos{color:var(--sage)}.mkt-v.neg{color:var(--red)}.mkt-v.neu{color:var(--ink)}
.trend-row{display:flex;align-items:center;gap:9px;padding:7px 9px;border-radius:7px;margin-bottom:3px;cursor:pointer;transition:all .15s;border:1px solid transparent}
.trend-row:hover{background:var(--panel);border-color:var(--b1)}
.trend-ico{width:30px;height:30px;border-radius:7px;border:1px solid var(--b1);background:var(--card);display:flex;align-items:center;justify-content:center;font-size:14px;flex-shrink:0}
.trend-nm{font-size:12px;font-weight:600;color:var(--t1);flex:1}
.trend-ct{font-size:9px;color:var(--t4);font-family:'JetBrains Mono',monospace;margin-top:1px}
.trend-tag{font-size:7.5px;font-weight:700;padding:2px 8px;border-radius:3px;border:1px solid;letter-spacing:.07em;font-family:'JetBrains Mono',monospace}
.trend-tag.hot{background:var(--red-bg);color:var(--red);border-color:var(--red-bd)}
.trend-tag.rise{background:var(--amber-bg);color:var(--amber);border-color:var(--amber-bd)}
.trend-tag.new{background:var(--sage-bg);color:var(--sage);border-color:var(--sage-bd)}
.imp-legend{display:flex;flex-direction:column}
.imp-leg-row{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid var(--panel)}
.imp-leg-row:last-child{border-bottom:none}
.imp-leg-pip{width:8px;height:8px;border-radius:2px;flex-shrink:0}
.imp-leg-lb{font-family:'JetBrains Mono',monospace;font-size:9px;font-weight:700;width:44px;letter-spacing:.07em}
.imp-leg-dc{font-size:11px;color:var(--t3);flex:1}
.imp-leg-ct{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--t3);font-weight:600}

/* Feed Status rows — health-row is also reused for the Refresh control,
   so the button must match these exactly: same font, size, weight,
   color and divider/border, just with the live-row swapped for a
   clickable element. */
.health-row{display:flex;justify-content:space-between;align-items:center;font-size:11px;padding:6px 0;border-bottom:1px solid var(--panel)}
.health-row:last-child{border-bottom:none}
.health-k{color:var(--t3);font-weight:500}
.health-v{font-family:'JetBrains Mono',monospace;font-size:10.5px;font-weight:600}
.health-v.ok{color:var(--sage)}.health-v.inf{color:var(--ink)}
.health-row.refresh-row{cursor:pointer;background:none;border:none;width:100%;text-align:left;transition:opacity .15s}
.health-row.refresh-row:hover{opacity:.7}
.health-row.refresh-row:hover .health-v.refresh-link{color:var(--yellow-dk)}
.health-v.refresh-link{color:var(--ink2);display:flex;align-items:center;gap:5px;cursor:pointer}
.refresh-spin{display:inline-block}
.refresh-spin.spinning{animation:refreshspin .7s linear infinite}
@keyframes refreshspin{to{transform:rotate(360deg)}}

.analytics-wrap{padding:16px;display:grid;grid-template-columns:1fr 1fr;gap:12px}
body.mobile .analytics-wrap{grid-template-columns:1fr}
.chart-card{background:var(--card);border:1px solid var(--b1);border-radius:10px;padding:16px;box-shadow:var(--s1)}
.chart-card.full{grid-column:1/-1}
body.mobile .chart-card.full{grid-column:1}
.cc-title{font-family:'Sora',sans-serif;font-size:9px;font-weight:700;letter-spacing:.15em;text-transform:uppercase;color:var(--t2);margin-bottom:14px;display:flex;align-items:center;gap:7px}
.cc-pip{width:3px;height:12px;background:var(--yellow);border-radius:2px}
.bar-chart{display:flex;align-items:flex-end;gap:7px;height:100px}
.bcol{flex:1;display:flex;flex-direction:column;align-items:center;gap:5px}
.bfill{width:100%;border-radius:3px 3px 0 0;min-height:4px;position:relative;cursor:pointer;transition:opacity .18s}
.bfill:hover{opacity:.8}
.bfill::after{content:attr(data-tip);position:absolute;top:-24px;left:50%;transform:translateX(-50%);background:var(--ink);color:#fff;font-size:9px;padding:2px 7px;border-radius:3px;white-space:nowrap;font-family:'JetBrains Mono',monospace;pointer-events:none;opacity:0;transition:opacity .15s}
.bfill:hover::after{opacity:1}
.blbl{font-size:8px;color:var(--t4);text-align:center;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;width:100%}
.donut-wrap{display:flex;align-items:center;gap:14px}
.donut-legend{display:flex;flex-direction:column;gap:8px;flex:1}
.dleg{display:flex;align-items:center;gap:8px;font-size:11px;color:var(--t2)}
.dleg-pip{width:8px;height:8px;border-radius:2px;flex-shrink:0}
.dleg-pct{font-family:'JetBrains Mono',monospace;font-weight:700;font-size:11px;color:var(--t1);margin-left:auto}
.spark-list{display:flex;flex-direction:column;gap:8px}
.spark-row{display:flex;align-items:center;gap:10px}
.spark-lbl{font-size:11px;font-weight:600;color:var(--t2);width:80px;flex-shrink:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.spark-bg{flex:1;height:5px;background:var(--b1);border-radius:3px;overflow:hidden}
.spark-fill{height:100%;border-radius:3px;background:var(--ink);opacity:.38}
.spark-v{font-family:'JetBrains Mono',monospace;font-size:10px;font-weight:600;color:var(--t2);width:18px;text-align:right;flex-shrink:0}
.tl-list{display:flex;flex-direction:column}
.tl-item{display:flex;gap:12px;padding:9px 0;position:relative}
.tl-item::before{content:'';position:absolute;left:6px;top:22px;bottom:-9px;width:1px;background:var(--b1)}
.tl-item:last-child::before{display:none}
.tl-dot{width:13px;height:13px;border-radius:50%;border:1.5px solid var(--b2);background:var(--card);flex-shrink:0;margin-top:3px;z-index:1}
.tl-body{flex:1;min-width:0}
.tl-title{font-size:11.5px;font-weight:600;color:var(--t1);margin-bottom:2px;line-height:1.38}
.tl-meta{font-size:9.5px;color:var(--t4);font-family:'JetBrains Mono',monospace}
.stat-row{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:14px}
.stat-tile{background:var(--panel);border:1px solid var(--b1);border-radius:8px;padding:12px;text-align:center}
.stat-n{font-family:'Sora',sans-serif;font-size:22px;font-weight:800;color:var(--ink);line-height:1}
.stat-l{font-size:8.5px;color:var(--t3);text-transform:uppercase;letter-spacing:.08em;font-weight:700;margin-top:4px}

/* ═══════════════════════════════════════════════
   BOOKMARKS VIEW
═══════════════════════════════════════════════ */
.bk-empty{padding:60px 24px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:14px}
.bk-empty-ico{font-size:44px;opacity:.18}
.bk-empty-t{font-size:14px;font-weight:700;color:var(--t3);font-family:'Sora',sans-serif}
.bk-empty-s{font-size:12px;color:var(--t4)}
.bk-bar{padding:14px 16px;border-bottom:1px solid var(--b1);background:var(--card);display:flex;align-items:center;justify-content:space-between}
.bk-bar-t{font-size:14px;font-weight:700;color:var(--t1);font-family:'Sora',sans-serif}
.bk-clear{font-size:11px;font-weight:600;background:var(--red-bg);border:1px solid var(--red-bd);color:var(--red);border-radius:5px;padding:5px 12px;cursor:pointer;transition:all .18s;font-family:'Inter',sans-serif}
.bk-clear:hover{background:var(--red);color:#fff}

/* ═══════════════════════════════════════════════
   MOBILE — MARKET PULSE VIEW (right screen)
═══════════════════════════════════════════════ */
.mob-view{display:none}
.mob-view.active{display:block}
.mob-section{background:var(--card);margin:12px 12px 0;border-radius:12px;border:1px solid var(--b1);overflow:hidden;box-shadow:var(--s1)}
.mob-section-hd{display:flex;align-items:center;justify-content:space-between;padding:13px 15px 11px;border-bottom:1px solid var(--b1)}
.mob-section-title{font-family:'Sora',sans-serif;font-size:10px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--ink);display:flex;align-items:center;gap:8px}
.mob-section-pip{width:3px;height:14px;background:var(--yellow);border-radius:2px}
.mob-view-all{font-size:11px;font-weight:600;color:var(--t3);background:none;border:none;cursor:pointer;font-family:'Inter',sans-serif}
.mm-item{display:flex;align-items:center;gap:11px;padding:11px 15px;border-bottom:1px solid var(--panel)}
.mm-item:last-child{border-bottom:none}
.mm-rank{font-family:'JetBrains Mono',monospace;font-size:9px;color:var(--t4);width:14px;text-align:center;font-weight:700;flex-shrink:0}
.mm-avatar{width:34px;height:34px;border-radius:9px;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;font-size:15px;flex-shrink:0;overflow:hidden}
.mm-info{flex:1;min-width:0}
.mm-name{font-size:13px;font-weight:600;color:var(--t1);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mm-bar-bg{height:2.5px;background:var(--b1);border-radius:2px;margin-top:4px}
.mm-bar{height:2.5px;border-radius:2px;background:var(--ink);opacity:.35}
.mm-count{font-family:'JetBrains Mono',monospace;font-size:12px;font-weight:700;color:var(--t2);flex-shrink:0}
.mp-table{padding:4px 0}
.mp-row{display:flex;align-items:center;justify-content:space-between;padding:11px 15px;border-bottom:1px solid var(--panel)}
.mp-row:last-child{border-bottom:none}
.mp-key{display:flex;align-items:center;gap:10px;font-size:12.5px;color:var(--t2);font-weight:500}
.mp-ico{font-size:16px;width:22px;text-align:center}
.mp-val{font-family:'JetBrains Mono',monospace;font-size:12.5px;font-weight:700;color:var(--ink)}
.mp-val.pos{color:var(--sage)}.mp-val.neg{color:var(--red)}.mp-val.hot{color:var(--amber)}
.trend-chips{display:flex;flex-wrap:wrap;gap:8px;padding:13px 15px 15px}
.trend-chip{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;font-weight:600;padding:7px 13px;border-radius:20px;border:1.5px solid var(--b2);background:var(--panel);color:var(--t2);cursor:pointer;font-family:'Inter',sans-serif;transition:all .18s}
.trend-chip:hover{border-color:var(--ink);color:var(--t1);background:#fff}
.trend-chip-ico{font-size:14px}
.notif-cta{background:linear-gradient(135deg,var(--ink) 0%,#1E3A52 100%);border-radius:12px;margin:12px 12px 16px;padding:20px 18px;display:flex;flex-direction:column;gap:14px;box-shadow:var(--s2)}
.notif-cta-t{font-family:'Sora',sans-serif;font-size:17px;font-weight:700;color:#fff;line-height:1.35}
.notif-cta-s{font-size:12.5px;color:rgba(255,255,255,.55);line-height:1.55}
.notif-cta-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--yellow);color:var(--ink);font-size:13px;font-weight:700;padding:12px 20px;border-radius:10px;border:none;cursor:pointer;font-family:'Inter',sans-serif;transition:all .18s;width:100%}
.notif-cta-btn:hover{background:var(--yellow-lt)}

/* ═══════════════════════════════════════════════
   ARTICLE MODAL
═══════════════════════════════════════════════ */
.modal-mask{position:fixed;inset:0;background:rgba(12,26,38,.6);backdrop-filter:blur(5px);z-index:1000;display:none;align-items:center;justify-content:center;padding:24px}
.modal-mask.open{display:flex}
body.mobile .modal-mask{padding:0}
.modal{background:var(--card);border-radius:14px;width:100%;max-width:680px;max-height:90vh;overflow-y:auto;box-shadow:var(--s3);display:flex;flex-direction:column}
body.mobile .modal{max-width:100%;max-height:100%;height:100%;border-radius:0}
.modal-head{background:var(--ink);padding:22px 22px 18px;border-radius:14px 14px 0 0;position:relative;flex-shrink:0}
body.mobile .modal-head{border-radius:0;padding:18px 16px 14px}
.modal-img{width:100%;height:200px;object-fit:cover;border-radius:14px 14px 0 0;display:block}
body.mobile .modal-img{height:160px;border-radius:0}
.modal-close-btn{position:absolute;top:14px;right:14px;width:30px;height:30px;border-radius:50%;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.14);color:rgba(255,255,255,.6);font-size:15px;cursor:pointer;display:flex;align-items:center;justify-content:center;transition:all .18s;line-height:1;z-index:5}
.modal-close-btn:hover{background:rgba(255,255,255,.18);color:#fff}
.modal-mbadges{display:flex;align-items:center;gap:7px;margin-bottom:10px;flex-wrap:wrap}
.modal-mtitle{font-family:'Sora',sans-serif;font-size:18px;font-weight:700;color:#fff;line-height:1.35;margin-bottom:10px}
body.mobile .modal-mtitle{font-size:16px}
.modal-mmeta{display:flex;align-items:center;gap:10px;font-family:'JetBrains Mono',monospace;font-size:9px;color:rgba(255,255,255,.42);flex-wrap:wrap}
.modal-msrc{color:var(--yellow-lt);font-weight:500}
.modal-content{padding:20px 22px;flex:1}
body.mobile .modal-content{padding:16px}
.modal-sec-t{font-family:'Sora',sans-serif;font-size:9px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--t4);margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid var(--b1)}
.modal-summary{font-size:13px;color:var(--t1);line-height:1.75;margin-bottom:18px}
.modal-kps{list-style:none;margin-bottom:18px;display:flex;flex-direction:column;gap:8px}
.modal-kps li{display:flex;align-items:flex-start;gap:9px;font-size:12.5px;color:var(--t2);line-height:1.55}
.modal-kps li::before{content:'→';color:var(--yellow-dk);font-weight:700;flex-shrink:0;font-family:'JetBrains Mono',monospace;margin-top:1px}
.modal-tags{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:18px}
.modal-tag{font-size:10px;font-weight:600;padding:4px 10px;border-radius:4px;border:1px solid var(--b1);background:var(--panel);color:var(--t2)}
.related-scroll{display:flex;gap:9px;overflow-x:auto;padding-bottom:2px}
.related-scroll::-webkit-scrollbar{height:3px}
.related-scroll::-webkit-scrollbar-track{background:var(--b1)}
.related-scroll::-webkit-scrollbar-thumb{background:var(--b2);border-radius:2px}
.rel-card{flex-shrink:0;width:180px;background:var(--panel);border:1px solid var(--b1);border-radius:7px;padding:10px 12px;cursor:pointer;transition:all .18s}
.rel-card:hover{border-color:var(--b2);background:var(--card)}
.rel-cat{font-size:8px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--t4);margin-bottom:5px}
.rel-title{font-size:11px;font-weight:600;color:var(--t1);line-height:1.4;font-family:'Sora',sans-serif}
.rel-src{font-size:9px;color:var(--t4);margin-top:5px;font-family:'JetBrains Mono',monospace}
.modal-foot{padding:13px 22px;border-top:1px solid var(--b1);background:var(--panel);border-radius:0 0 14px 14px;display:flex;align-items:center;justify-content:space-between;flex-shrink:0;gap:10px;flex-wrap:wrap}
body.mobile .modal-foot{padding:12px 16px;border-radius:0}
.modal-read-btn{display:inline-flex;align-items:center;gap:7px;background:var(--ink);color:#fff;border-radius:8px;padding:10px 18px;font-size:12px;font-weight:700;border:none;cursor:pointer;transition:all .18s;font-family:'Inter',sans-serif}
.modal-read-btn:hover{background:var(--ink2)}
.modal-save-btn{display:inline-flex;align-items:center;gap:7px;background:transparent;border:1.5px solid var(--b2);color:var(--t2);border-radius:8px;padding:10px 14px;font-size:12px;font-weight:600;cursor:pointer;transition:all .18s;font-family:'Inter',sans-serif}
.modal-save-btn:hover,.modal-save-btn.saved{border-color:var(--yellow);background:rgba(255,179,0,.1);color:var(--yellow-dk)}
body.mobile .modal-read-btn,.body.mobile .modal-save-btn{flex:1;justify-content:center}

/* ═══════════════════════════════════════════════
   TOAST
═══════════════════════════════════════════════ */
.toast{position:fixed;bottom:76px;right:16px;background:var(--ink);color:#fff;border-radius:9px;padding:10px 14px;font-size:12px;font-weight:600;box-shadow:var(--s3);z-index:2000;display:flex;align-items:center;gap:8px;opacity:0;transform:translateY(10px);transition:all .26s;pointer-events:none}
body.desktop .toast{bottom:22px;right:22px}
.toast.show{opacity:1;transform:translateY(0)}
.toast-ico{font-size:14px}
.no-res{padding:50px 24px;text-align:center;display:flex;flex-direction:column;align-items:center;gap:14px}
.no-res-ico{font-size:38px;opacity:.18}
.no-res-t{font-size:13px;font-weight:700;color:var(--t3);font-family:'Sora',sans-serif}
.no-res-s{font-size:12px;color:var(--t4)}

/* ═══════════════════════════════════════════════
   DESKTOP ≤1100 hide sidebar
═══════════════════════════════════════════════ */
@media(max-width:1100px){
  body.desktop .page-shell{grid-template-columns:1fr}
  body.desktop .sidebar-desktop{display:none}
  body.desktop .analytics-wrap{grid-template-columns:1fr}
}
</style>
</head>
<body class="desktop">

<!-- ─── DESKTOP TICKER ─── -->
<div class="desktop-ticker">
  <div class="ticker-lbl"><div class="tk-dot"></div>LIVE</div>
  <div class="ticker-railwrap"><div class="ticker-rail" id="ticker-rail"></div></div>
</div>

<!-- ─── DESKTOP HEADER ─── -->
<header class="desktop-header">
  <div class="brand">
    <div class="brand-logo" id="brand-logo-desk">__LOGO_HTML__</div>
    <div class="brand-sep"></div>
    <div>
      <div class="brand-title">DC Intelligence Hub</div>
      <div class="brand-sub">Data Center News · Global &amp; India</div>
    </div>
  </div>
  <nav class="hdr-nav">
    <button class="nav-btn active" data-view="news" onclick="switchView('news',this)">📰 News Feed</button>
    <button class="nav-btn" data-view="analytics" onclick="switchView('analytics',this)">📊 Analytics</button>
    <button class="nav-btn" data-view="bookmarks" onclick="switchView('bookmarks',this)">🔖 Saved <span class="nb-badge" id="bk-badge-desk"></span></button>
  </nav>
  <div class="hdr-right">
  <button class="logout-btn" onclick="doLogout()">🚪 Logout</button>
  <div class="live-chip"><div class="live-dot"></div>LIVE</div>
  <div class="hdr-time" id="hdr-clock">—</div>
</div>
</header>

<!-- ─── DESKTOP SIGNAL BOARD ─── -->
<div class="desktop-signal">
  <div class="sig-chip"><div class="sig-icon">📄</div><div><div class="sig-val" id="sig-total">0</div><div class="sig-lbl">Articles</div><div class="sig-delta sig-up">▲ Live</div></div></div>
  <div class="sig-chip"><div class="sig-icon">🇮🇳</div><div><div class="sig-val" id="sig-india">0</div><div class="sig-lbl">India Stories</div><div class="sig-delta sig-up">▲ Focus</div></div></div>
  <div class="sig-chip"><div class="sig-icon">⚠</div><div><div class="sig-val" id="sig-high">0</div><div class="sig-lbl">High Impact</div><div class="sig-delta sig-warn">! Priority</div></div></div>
  <div class="sig-chip"><div class="sig-icon">🏢</div><div><div class="sig-val" id="sig-cos">0</div><div class="sig-lbl">Entities</div><div class="sig-delta sig-neu">● Tracked</div></div></div>
  <div class="sig-chip"><div class="sig-icon">🌐</div><div><div class="sig-val" id="sig-src">0</div><div class="sig-lbl">Sources</div><div class="sig-delta sig-up">▲ Active</div></div></div>
  <div class="sig-spacer"></div>
  <button class="sig-analysis-btn" onclick="goToCompanyAnalysis()">
    <div class="sig-analysis-ico">🏢</div>
    <div class="sig-analysis-txt">
      <div class="sig-analysis-t">Company Analysis ▾</div>
      <div class="sig-analysis-s">Analyze any company</div>
    </div>
  </button>
</div>

<!-- ─── MOBILE HEADER ─── -->
<header class="mob-header">
  <div class="mob-brand">
    <div class="mob-logo-wrap" id="mob-logo-wrap">__MOB_LOGO__</div>
    <div style="margin-left:10px">
      <div class="mob-brand-name">DataCenter Dynamics</div>
      <div class="mob-brand-sub">Intelligence Hub</div>
    </div>
  </div>
  <div class="mob-header-right">
    <button class="mob-icon-btn" onclick="openSearchFocus()">🔍</button>
    <button class="mob-icon-btn" style="position:relative" onclick="switchMobView('bookmarks')">🔖<span id="bk-badge-mob" style="position:absolute;top:3px;right:3px;width:7px;height:7px;background:var(--yellow);border-radius:50%;display:none;border:1.5px solid var(--ink)"></span></button>
    <button class="mob-icon-btn" onclick="doLogout()">🚪</button>
    <div class="mob-live-pill"><div class="mob-live-dot"></div>LIVE</div>
  </div>
</header>

<!-- ─── MOBILE STATS RIBBON ─── -->
<div class="mob-stats" id="mob-stats-ribbon">
  <div class="mob-stat active" onclick="mobStatClick(this,'total')"><div class="mob-stat-val" id="mob-sig-total">0</div><div class="mob-stat-lbl">Articles</div></div>
  <div class="mob-stat" onclick="mobStatClick(this,'rich')"><div class="mob-stat-val" id="mob-sig-rich">0</div><div class="mob-stat-lbl">Rich Stories</div></div>
  <div class="mob-stat" onclick="mobStatClick(this,'high')"><div class="mob-stat-val" id="mob-sig-high">0</div><div class="mob-stat-lbl">High Impact</div></div>
  <div class="mob-stat" onclick="mobStatClick(this,'events')"><div class="mob-stat-val" id="mob-sig-events">0</div><div class="mob-stat-lbl">Events</div></div>
  <div class="mob-stat" onclick="mobStatClick(this,'sources')"><div class="mob-stat-val" id="mob-sig-sources">0</div><div class="mob-stat-lbl">Sources</div></div>
  <div class="mob-stat mob-stat-analysis" onclick="goToCompanyAnalysis()"><div class="mob-stat-val">🏢</div><div class="mob-stat-lbl">Company<br>Analysis</div></div>
</div>

<!-- ─── MAIN SHELL ─── -->
<div class="page-shell">
  <!-- FEED COLUMN (shared desktop+mobile) -->
  <div class="feed-col" id="feed-col">

    <!-- ── DESKTOP: News / Analytics / Bookmarks views ── -->
    <div id="view-news">
      <div class="featured-wrap">
        <div class="featured-label"><div class="feat-label-line"></div><span>Featured Story</span><div class="feat-label-line"></div></div>
        <div class="featured-card" id="feat-card">
          <div class="feat-bg" id="feat-bg"></div>
          <div class="feat-overlay"></div>
          <button id="feat-prev" class="feat-arrow" onclick="event.stopPropagation();featNav(-1)">‹</button>
          <button id="feat-next" class="feat-arrow" onclick="event.stopPropagation();featNav(1)">›</button>
          <div class="feat-body" id="feat-body"></div>
        </div>
      </div>

      <div class="feed-bar" id="feed-bar">
        <div class="search-box">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <input class="search-inp" id="search-inp" type="text" placeholder="Search news, companies, topics…">
        </div>
        <div class="filter-row-1">
          <div class="period-seg">
            <button class="pseg" id="pseg-d" onclick="setPeriod('daily')">Daily</button>
            <button class="pseg" id="pseg-w" onclick="setPeriod('weekly')">Weekly</button>
            <button class="pseg" id="pseg-m" onclick="setPeriod('monthly')">Monthly</button>
            <button class="pseg on" id="pseg-a" onclick="setPeriod('all')">All</button>
          </div>
          <div class="region-seg">
            <button class="rseg on" id="rseg-gl" onclick="setRegion('All')">🌍 Global</button>
            <button class="rseg" id="rseg-in" onclick="setRegion('India')">🇮🇳 In India</button>
          </div>
          <select class="sort-sel" id="sort-sel" onchange="render()">
            <option value="newest">Relevant</option>
            <option value="impact">By Impact</option>
            <option value="company">By Company</option>
          </select>
        </div>
        <div class="cat-pills" id="cat-pills">
          <button class="cpill on" data-cat="All">All</button>
          <button class="cpill" data-cat="AI / GPU">AI</button>
          <button class="cpill" data-cat="DC Expansion">Expansion</button>
          <button class="cpill" data-cat="AI / GPU">All / GPU</button>
          <button class="cpill" data-cat="Cloud">Cloud</button>
          <button class="cpill" data-cat="Power">Power</button>
          <button class="cpill" data-cat="Cooling">Cooling</button>
          <button class="cpill" data-cat="Investment">Investment</button>
          <button class="cpill" data-cat="M&A">M&amp;A</button>
        </div>
      </div>

      <div id="feed-area"></div>
    </div>

    <div id="view-analytics" style="display:none"><div id="analytics-area"></div></div>
    <div id="view-bookmarks" style="display:none"><div id="bk-area"></div></div>

    <!-- ── MOBILE: Market Pulse view ── -->
    <div id="mob-view-market" class="mob-view" style="display:none">
      <!-- Most Mentioned -->
      <div class="mob-section">
        <div class="mob-section-hd">
          <div class="mob-section-title"><div class="mob-section-pip"></div>🏆 Most Mentioned</div>
          <button class="mob-view-all">View all</button>
        </div>
        <div id="mob-mm-list"></div>
      </div>

      <!-- News Sources -->
      <div class="mob-section" style="margin-top:12px">
        <div class="mob-section-hd">
          <div class="mob-section-title"><div class="mob-section-pip"></div>📡 News Sources</div>
        </div>
        <div id="mob-src-list"></div>
      </div>

      <!-- India Market Pulse -->
      <div class="mob-section" style="margin-top:12px">
        <div class="mob-section-hd">
          <div class="mob-section-title"><div class="mob-section-pip"></div>🇮🇳 India Market Pulse</div>
          <button class="mob-view-all">View all</button>
        </div>
        <div class="mp-table">
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">📄</span>India Stories</div><div class="mp-val" id="mob-mp-total">0</div></div>
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">📊</span>India Share</div><div class="mp-val pos" id="mob-mp-share">0%</div></div>
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">⚠️</span>High Impact</div><div class="mp-val neg" id="mob-mp-high">0</div></div>
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">🔥</span>Top Segment</div><div class="mp-val hot" id="mob-mp-seg">—</div></div>
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">🏆</span>Top Entity</div><div class="mp-val" id="mob-mp-top">—</div></div>
          <div class="mp-row"><div class="mp-key"><span class="mp-ico">💰</span>Market Size '26<span style="font-size:9px;color:var(--t4);margin-left:4px">ref</span></div><div class="mp-val">$6.2 Billion</div></div>
        </div>
      </div>

      <!-- Trending Topics -->
      <div class="mob-section" style="margin-top:12px">
        <div class="mob-section-hd">
          <div class="mob-section-title"><div class="mob-section-pip"></div>🔥 Trending Topics</div>
          <button class="mob-view-all">View all</button>
        </div>
        <div class="trend-chips">
          <div class="trend-chip" onclick="filterByTrend('AI Infrastructure')"><span class="trend-chip-ico">🤖</span>AI Infrastructure</div>
          <div class="trend-chip" onclick="filterByTrend('Sustainability')"><span class="trend-chip-ico">♻️</span>Sustainability</div>
          <div class="trend-chip" onclick="filterByTrend('GPU')"><span class="trend-chip-ico">⚡</span>GPU</div>
          <div class="trend-chip" onclick="filterByTrend('Edge DC')"><span class="trend-chip-ico">🏙️</span>Edge DC</div>
          <div class="trend-chip" onclick="filterByTrend('Power Cooling')"><span class="trend-chip-ico">❄️</span>Power Cooling</div>
          <div class="trend-chip" onclick="filterByTrend('Hyperscale')"><span class="trend-chip-ico">🌐</span>Hyperscale</div>
          <div class="trend-chip" onclick="filterByTrend('Liquid Cooling')"><span class="trend-chip-ico">🌊</span>Liquid Cooling</div>
          <div class="trend-chip" onclick="filterByTrend('Investment')"><span class="trend-chip-ico">💰</span>Investment</div>
        </div>
      </div>

      <!-- Notification CTA -->
      <div class="notif-cta">
        <div>
          <div class="notif-cta-t">Stay Ahead in<br>Data Center Industry</div>
          <div class="notif-cta-s" style="margin-top:8px">Get the most relevant news, insights and market updates delivered to you.</div>
        </div>
        <button class="notif-cta-btn" onclick="showToast('🔔','Notifications enabled!')">🔔 Enable Notifications</button>
      </div>
    </div>

  </div><!-- /feed-col -->

  <!-- DESKTOP SIDEBAR -->
  <div class="sidebar-desktop">
    <div class="sb"><div class="sb-title">🏆 Most Mentioned</div><div id="mm-area"></div></div>
    <div class="sb"><div class="sb-title">📡 News Sources</div><div id="src-area"></div></div>
    <div class="sb">
      <div class="sb-title">🇮🇳 India Market Pulse</div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">📄</span>India Stories</div><div class="mkt-v neu" id="mp-total">0</div></div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">📊</span>India Share</div><div class="mkt-v pos" id="mp-share">0%</div></div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">⚠</span>High Impact</div><div class="mkt-v neg" id="mp-high">0</div></div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">🔥</span>Top Segment</div><div class="mkt-v neu" id="mp-seg">—</div></div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">🏆</span>Top Entity</div><div class="mkt-v pos" id="mp-top">—</div></div>
      <div class="mkt-row"><div class="mkt-k"><span class="mkt-ico">💰</span>Market Size '26</div><div class="mkt-v neu">$6.2 Billion</div></div>
    </div>
    <div class="sb">
      <div class="sb-title">🔥 Trending Topics</div>
      <div class="trend-row"><div class="trend-ico">🤖</div><div class="trend-nm">GPU Infrastructure<div class="trend-ct">AI workloads</div></div><div class="trend-tag hot">HOT</div></div>
      <div class="trend-row"><div class="trend-ico">☁️</div><div class="trend-nm">AI Cloud Expansion<div class="trend-ct">Hyperscale</div></div><div class="trend-tag hot">HOT</div></div>
      <div class="trend-row"><div class="trend-ico">🌊</div><div class="trend-nm">Liquid Cooling<div class="trend-ct">High density</div></div><div class="trend-tag rise">RISING</div></div>
      <div class="trend-row"><div class="trend-ico">♻️</div><div class="trend-nm">Renewable Energy<div class="trend-ct">Green DC</div></div><div class="trend-tag rise">RISING</div></div>
      <div class="trend-row"><div class="trend-ico">🔌</div><div class="trend-nm">Optical Fiber<div class="trend-ct">Network</div></div><div class="trend-tag new">NEW</div></div>
    </div>
    <div class="sb">
      <div class="sb-title">🎯 Impact Breakdown</div>
      <div class="imp-legend">
        <div class="imp-leg-row"><div class="imp-leg-pip" style="background:var(--red)"></div><div class="imp-leg-lb" style="color:var(--red)">HIGH</div><div class="imp-leg-dc">Major industry signal</div><div class="imp-leg-ct" id="il-h">0</div></div>
        <div class="imp-leg-row"><div class="imp-leg-pip" style="background:var(--amber)"></div><div class="imp-leg-lb" style="color:var(--amber)">MED</div><div class="imp-leg-dc">Moderate impact</div><div class="imp-leg-ct" id="il-m">0</div></div>
        <div class="imp-leg-row"><div class="imp-leg-pip" style="background:var(--sage)"></div><div class="imp-leg-lb" style="color:var(--sage)">LOW</div><div class="imp-leg-dc">Routine update</div><div class="imp-leg-ct" id="il-l">0</div></div>
      </div>
    </div>
    <div class="sb">
      <div class="sb-title">🛰 Feed Status</div>
      <div class="health-row"><div class="health-k">Data Source</div><div class="health-v ok">● Active</div></div>
      <div class="health-row"><div class="health-k">Refresh Cycle</div><div class="health-v inf">30 min</div></div>
      <div class="health-row"><div class="health-k">Last Sync</div><div class="health-v ok" id="last-sync">—</div></div>
      <button class="health-row refresh-row" id="refresh-now-btn" onclick="doRefreshNow(this)">
        <div class="health-k">Refresh Now</div>
        <div class="health-v refresh-link"><span class="refresh-spin" id="refresh-spin-ico">⟳</span><span id="refresh-label">Tap to sync</span></div>
      </button>
    </div>
  </div>
</div><!-- /page-shell -->

<!-- ─── MOBILE BOTTOM NAV (5 tabs) ─── -->
<nav class="bottom-nav-mobile">
  <button class="bn-item active" id="bn-home" onclick="switchMobView('news')">
    <span class="bn-ico">🏠</span><span class="bn-lbl">Home</span>
  </button>
  <button class="bn-item" id="bn-news-tab" onclick="switchMobView('newsonly')">
    <span class="bn-ico">📰</span><span class="bn-lbl">News</span>
  </button>
  <button class="bn-item" id="bn-market" onclick="switchMobView('market')">
    <span class="bn-ico">📊</span><span class="bn-lbl">Market Pulse</span>
  </button>
  <button class="bn-item" id="bn-saved" onclick="switchMobView('bookmarks')">
    <span class="bn-ico">🔖</span><span class="bn-lbl">Saved</span>
    <span class="bn-badge-dot" id="bn-badge-dot"></span>
  </button>
  <button class="bn-item" id="bn-more" onclick="switchMobView('analytics')">
    <span class="bn-ico">···</span><span class="bn-lbl">More</span>
  </button>
</nav>

<!-- MODAL -->
<div class="modal-mask" id="modal-mask" onclick="closeModal()">
  <div class="modal" id="modal-inner" onclick="event.stopPropagation()"></div>
</div>

<!-- TOAST -->
<div class="toast" id="toast"><span class="toast-ico">✅</span><span id="toast-msg"></span></div>

<script>
const A = __ARTICLES_JSON__;
const INITIAL_VIEW = __INITIAL_VIEW__;
const FEAT = A.filter(a=>a.imp==='H').length ? A.filter(a=>a.imp==='H') : A.slice(0,6);
const catMap={'DC Expansion':'exp','AI / GPU':'ai','Cloud':'cloud','Power':'power','Cooling':'cool','Investment':'inv','General':'gen','M&A':'ma'};
const catLbl={'DC Expansion':'DC EXPANSION','AI / GPU':'AI / GPU','Cloud':'CLOUD','Power':'POWER','Cooling':'COOLING','Investment':'INVESTMENT','General':'GENERAL','M&A':'M&A'};
let filtered=[...A], page=1, PER=10, aCat='All', aReg='All', aPeriod='all', srch='', aSrc='All';
let isMobile=false;
let mobCurrentView='news'; // news | newsonly | market | bookmarks | analytics

function detectMobile(){
  isMobile=window.innerWidth<=700;
  document.body.classList.toggle('mobile',isMobile);
  document.body.classList.toggle('desktop',!isMobile);
}
detectMobile();
window.addEventListener('resize',()=>{detectMobile();});

// ─── BOOKMARKS ───
function loadBookmarks(){try{const s=localStorage.getItem('dc_bookmarks');return s?new Set(JSON.parse(s)):new Set();}catch(e){return new Set();}}
function saveBookmarks(){try{localStorage.setItem('dc_bookmarks',JSON.stringify([...bookmarks]));}catch(e){}}
let bookmarks=loadBookmarks();

function esc(s){const d=document.createElement('div');d.textContent=s==null?'':String(s);return d.innerHTML;}
function escAttr(s){return esc(s).replace(/"/g,'&quot;').replace(/'/g,'&#39;');}

// ─── COMPANY LOGOS (best-effort, graceful fallback to 🏢) ───
// Article "company" strings come from scraped headlines, not a curated
// domain list, so there is no reliable id to key a logo off. We guess a
// plausible root domain from the name (stripping legal suffixes/punct)
// and try Clearbit's free logo endpoint; if it 404s the onerror swaps in
// the emoji fallback with no visible broken-image flash.
function guessSlug(name){
  let n = String(name||'').toLowerCase();
  n = n.replace(/\b(inc|incorporated|corp|corporation|ltd|limited|llc|plc|group|holdings|technologies|technology|company|co)\b\.?/g,'');
  n = n.replace(/[^a-z0-9]+/g,'');
  return n;
}
function companyLogoHtml(name, px){
  px = px || 26;
  const slug = guessSlug(name);
  if(!slug) return '🏢';
  const safeSlug = escAttr(slug);
  const domain = safeSlug + '.com';
  // Clearbit only covers a subset of (mostly bigger, US-centric) domains,
  // so the guessed ".com" often 404s for regional/Indian companies.
  // Google's favicon service indexes almost any domain, so try that next
  // before giving up to the 🏢 emoji.
  return `<img src="https://logo.clearbit.com/${domain}?size=128" alt=""
      data-fallback="https://www.google.com/s2/favicons?domain=${domain}&sz=128"
      style="width:100%;height:100%;object-fit:contain;display:block"
      onerror="logoFallback(this)">
    <span style="display:none;width:100%;height:100%;align-items:center;justify-content:center;font-size:${Math.round(px*0.6)}px">🏢</span>`;
}
function logoFallback(img){
  const next = img.dataset.fallback;
  if(next){
    img.dataset.fallback = '';
    img.src = next;
    return;
  }
  img.style.display = 'none';
  if(img.nextElementSibling) img.nextElementSibling.style.display = 'flex';
}

// ─── TICKER ───
(function(){
  let h='';
  const pool=A.slice(0,16);
  (pool.length?pool:A).forEach(a=>{
    h+=`<div class="ti"><b>${esc(a.co)}</b><span class="ti-badge ti-${a.imp}">${a.imp==='H'?'HIGH':a.imp==='M'?'MED':'LOW'}</span><span>${esc(a.title.slice(0,60))}</span></div>`;
  });
  const el=document.getElementById('ticker-rail');
  if(el)el.innerHTML=h+h;
})();

// ─── CLOCK ───
function tick(){
  const n=new Date();
  const d=n.toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'}).toUpperCase();
  const t=n.toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
  const el=document.getElementById('hdr-clock');if(el)el.innerHTML=d+'<br>'+t+' IST';
  const ls=document.getElementById('last-sync');if(ls)ls.textContent=t+' IST';
}
tick();setInterval(tick,1000);

// ─── MANUAL REFRESH (Feed Status panel) ───
// Forces an immediate, full reload of the parent Streamlit app rather
// than waiting on the 50s cache TTL / 60s autorefresh tick. The query
// param tells the Python side to clear st.cache_data before the next
// script run, so the user sees genuinely fresh data, not a cached copy.
// ─── COMPANY ANALYSIS NAV (bridge-based, preserves login session) ───
function sendToDCBridge(data){
  try{
    const pdoc = window.parent.document;
    const input = pdoc.querySelector('input[placeholder="__DC_BRIDGE__"]');
    if(!input){ console.error('DC bridge: hidden input not found'); return; }
    const nativeSetter = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, 'value').set;
    nativeSetter.call(input, JSON.stringify(data));
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, key: 'Enter', code: 'Enter', keyCode: 13, which: 13 }));
    input.blur();
  }catch(e){ console.error('DC bridge error', e); }
}
function goToCompanyAnalysis(){
  sendToDCBridge({action: 'go_company_analysis'});
}
function doLogout(){
  sendToDCBridge({action: 'logout'});
}

function doRefreshNow(btn){
  const ico=document.getElementById('refresh-spin-ico');
  const lbl=document.getElementById('refresh-label');
  if(ico)ico.classList.add('spinning');
  if(lbl)lbl.textContent='Syncing…';
  if(btn)btn.disabled=true;
  try{
    const top=window.parent || window;
    const url=new URL(top.location.href);
    url.searchParams.set('refresh','1');
    top.location.href=url.toString();
  }catch(e){
    window.location.reload();
  }
}

// ─── SVG THUMBS ───
const THEMES={'DC Expansion':{bg:'#1E3A52',acc:'#FFB300',icon:'🏗️'},'AI / GPU':{bg:'#2A1A40',acc:'#9B78C0',icon:'🤖'},'Cloud':{bg:'#1A3A3C',acc:'#5ABFAF',icon:'☁️'},'Power':{bg:'#3A2010',acc:'#FFB300',icon:'⚡'},'Cooling':{bg:'#102A1E',acc:'#5ABF8A',icon:'🌊'},'Investment':{bg:'#302A10',acc:'#D4B870',icon:'💰'},'General':{bg:'#1E2430',acc:'#9AA8B0',icon:'📰'},'M&A':{bg:'#2A1010',acc:'#E8A090',icon:'🤝'}};
function svgThumb(a){const t=THEMES[a.cat]||THEMES['General'];return`<svg viewBox="0 0 110 82" xmlns="http://www.w3.org/2000/svg"><rect width="110" height="82" fill="${t.bg}"/><rect x="0" y="72" width="110" height="10" fill="${t.acc}" opacity=".18"/><text x="55" y="46" font-size="28" text-anchor="middle" dominant-baseline="middle">${t.icon}</text></svg>`;}
function thumbHtml(a){if(a.img)return`<img src="${escAttr(a.img)}" alt="" onerror="this.parentNode.innerHTML=window.svgFallback(${a.id})">`;return svgThumb(a);}
window.svgFallback=function(id){const a=A.find(x=>x.id===id);return a?svgThumb(a):'';};

// ─── FEATURED CARD ───
const BG=['linear-gradient(135deg,#0C1A26 0%,#1E3A52 50%,#0C1A26 100%)','linear-gradient(135deg,#160828 0%,#2E1050 50%,#160828 100%)','linear-gradient(135deg,#0A200E 0%,#1A4A22 50%,#0A200E 100%)','linear-gradient(135deg,#201008 0%,#402818 50%,#201008 100%)','linear-gradient(135deg,#0A1830 0%,#1E3A5A 50%,#0A1830 100%)','linear-gradient(135deg,#1A1028 0%,#302040 50%,#1A1028 100%)'];
let featIdx=0,featTimer;
function renderFeat(){
  if(!FEAT.length)return;
  const f=FEAT[featIdx];
  const bg=document.getElementById('feat-bg');
  if(f.img){bg.style.background='';bg.innerHTML=`<img src="${escAttr(f.img)}" alt="" onerror="this.parentNode.style.background='${BG[featIdx%BG.length]}';this.remove();">`;}
  else{bg.innerHTML='';bg.style.background=BG[featIdx%BG.length];}
  const impLbl=f.imp==='H'?'HIGH IMPACT':f.imp==='M'?'MED IMPACT':'LOW IMPACT';
  document.getElementById('feat-body').innerHTML=`
    <div class="feat-badges">
      ${f.imp==='H'?'<div class="feat-badge-break"><div class="feat-badge-dot"></div>BREAKING</div>':''}
      <span class="feat-badge-imp ${f.imp}">${impLbl}</span>
      <span class="feat-badge-cat">${catLbl[f.cat]||esc(f.cat)}</span>
      <span class="feat-badge-cat">${f.reg==='India'?'🇮🇳 India':'🌐 Global'}</span>
    </div>
    <div class="feat-title">${esc(f.title)}</div>
    <div class="feat-sum">${esc(f.sum.slice(0,160))}${f.sum.length>160?'…':''}</div>
    <div class="feat-meta"><span class="feat-src">📡 ${esc(f.src)}</span><span>· ${esc(f.time)}</span><span>· ${esc(f.co)}</span></div>
    <div class="feat-actions">
      ${f.url?`<button class="feat-read" onclick="event.stopPropagation();window.open('${escAttr(f.url)}','_blank')">Read on ${esc(f.src)} ↗</button>`:''}
      <button class="feat-save" onclick="event.stopPropagation();toggleBk(${f.id})">${bookmarks.has(f.id)?'✅ Saved':'🔖 Save'}</button>
      <div class="feat-dots">${FEAT.slice(0,8).map((_,i)=>`<div class="feat-dot ${i===featIdx?'on':''}" onclick="event.stopPropagation();featGo(${i})"></div>`).join('')}</div>
    </div>`;
  document.getElementById('feat-card').onclick=()=>openModal(f.id);
}
function featGo(n){featIdx=(n+FEAT.length)%FEAT.length;renderFeat();clearInterval(featTimer);featTimer=setInterval(()=>featGo(featIdx+1),8000);}
function featNav(d){featGo(featIdx+d);}
if(FEAT.length){featTimer=setInterval(()=>featGo(featIdx+1),8000);renderFeat();}

// ─── FILTERS ───
const PERIOD_MS={daily:864e5,weekly:6048e5,monthly:2592e6};
function inPeriod(a){if(aPeriod==='all')return true;if(!a.ts)return false;const t=Date.parse(a.ts);if(isNaN(t))return false;return(Date.now()-t)<=PERIOD_MS[aPeriod];}
document.getElementById('search-inp').addEventListener('input',e=>{srch=e.target.value.toLowerCase();page=1;render();});
document.getElementById('cat-pills').addEventListener('click',e=>{const b=e.target.closest('.cpill');if(!b)return;document.querySelectorAll('.cpill').forEach(x=>x.classList.remove('on'));b.classList.add('on');aCat=b.dataset.cat;page=1;render();});
function setRegion(r){aReg=r;document.getElementById('rseg-gl').classList.toggle('on',r==='All');document.getElementById('rseg-in').classList.toggle('on',r==='India');page=1;render();}
function setPeriod(p){aPeriod=p;page=1;['d','w','m','a'].forEach(x=>document.getElementById('pseg-'+x).classList.remove('on'));const map={daily:'d',weekly:'w',monthly:'m',all:'a'};document.getElementById('pseg-'+(map[p]||'a')).classList.add('on');render();}
function applyFilters(){
  filtered=A.filter(a=>{
    if(!inPeriod(a))return false;
    if(srch){const h=(a.title+' '+a.sum+' '+a.co+' '+a.cat).toLowerCase();if(!h.includes(srch))return false;}
    if(aCat!=='All'&&a.cat!==aCat)return false;
    if(aReg==='India'&&a.reg!=='India')return false;
    if(aSrc!=='All'&&a.src!==aSrc)return false;
    return true;
  });
  const s=document.getElementById('sort-sel').value;
  if(s==='impact'){const o={H:0,M:1,L:2};filtered.sort((a,b)=>o[a.imp]-o[b.imp]);}
  else if(s==='company'){filtered.sort((a,b)=>a.co.localeCompare(b.co));}
  updateSignals();updateMostMentioned();updateIndiaPulse();updateSources();
}

// ─── SOURCE FILTER ───
function filterBySource(src){
  aSrc=(aSrc===src)?'All':src;
  page=1;render();
}
function updateSources(){
  const ct={};filtered.forEach(a=>{ct[a.src]=(ct[a.src]||0)+1;});
  const top=Object.entries(ct).sort((a,b)=>b[1]-a[1]).slice(0,10);
  const mx=top.length?top[0][1]:1;
  const rowHtml=([s,n])=>`<div class="co-row ${aSrc===s?'active-src':''}" onclick="filterBySource('${escAttr(s)}')"><div class="co-avatar">📡</div><div class="co-info"><div class="co-name">${esc(s)}</div><div class="co-bar-bg"><div class="co-bar" style="width:${Math.round(n/mx*100)}%"></div></div></div><div class="co-n">${n}</div></div>`;
  const mmRowHtml=([s,n])=>`<div class="mm-item ${aSrc===s?'active-src':''}" onclick="filterBySource('${escAttr(s)}')"><div class="mm-avatar">📡</div><div class="mm-info"><div class="mm-name">${esc(s)}</div><div class="mm-bar-bg"><div class="mm-bar" style="width:${Math.round(n/mx*100)}%"></div></div></div><div class="mm-count">${n}</div></div>`;
  const clearRow=aSrc!=='All'?`<div class="co-row clear-src" onclick="filterBySource('${escAttr(aSrc)}')">✕ Clear filter (${esc(aSrc)})</div>`:'';
  const dEl=document.getElementById('src-area');
  if(dEl)dEl.innerHTML=clearRow+top.map(rowHtml).join('');
  const mEl=document.getElementById('mob-src-list');
  if(mEl)mEl.innerHTML=clearRow+top.map(mmRowHtml).join('');
}

// ─── RENDER FEED ───
function impLbl(c){return c==='H'?'HIGH':c==='M'?'MEDIUM':'LOW';}
function render(){
  applyFilters();
  const area=document.getElementById('feed-area');
  if(!filtered.length){area.innerHTML='<div class="no-res"><div class="no-res-ico">🔍</div><div class="no-res-t">No articles found</div><div class="no-res-s">Try adjusting your search, period or filters</div></div>';return;}
  const total=Math.ceil(filtered.length/PER);page=Math.max(1,Math.min(page,total));
  const slice=filtered.slice((page-1)*PER,page*PER);

  let h=`<div class="sec-hd"><div class="sec-line"></div><div class="sec-txt"><div class="sec-pip"></div>Latest News<span class="sec-count">${filtered.length}</span></div><div class="sec-line"></div></div><div class="news-list">`;

  slice.forEach(a=>{
    const isIN=a.reg==='India',saved=bookmarks.has(a.id);
    if(isMobile){
      // Mobile: horizontal card — thumb on left, info on right
      h+=`<div class="nc" onclick="openModal(${a.id})">
        <div class="nc-strip ${a.imp}"></div>
        <div class="nc-thumb">${thumbHtml(a)}</div>
        <div style="flex:1;display:flex;flex-direction:column;min-width:0">
          <div class="nc-body">
            <div class="nc-top">
              <span class="nc-cat ${catMap[a.cat]||'gen'}">${catLbl[a.cat]||esc(a.cat)}</span>
              <span class="nc-reg ${isIN?'IN':'GL'}">${isIN?'🇮🇳 India':'🌐 Global'}</span>
            </div>
            <div class="nc-title">${esc(a.title)}</div>
            <div class="nc-sum">${esc(a.sum)}</div>
            <div class="nc-meta"><span class="nc-src">${esc(a.src)}</span><span>· ${esc(a.time)}</span></div>
          </div>
          <div class="nc-right">
            <span class="imp-badge ${a.imp}">${impLbl(a.imp)}</span>
            <div class="nc-btns">
              ${a.url?`<button class="btn-read" onclick="event.stopPropagation();window.open('${escAttr(a.url)}','_blank')">Read ↗</button>`:''}
              <button class="btn-bk ${saved?'saved':''}" onclick="event.stopPropagation();toggleBk(${a.id})">${saved?'✅':'🔖'}</button>
            </div>
          </div>
        </div>
      </div>`;
    } else {
      // Desktop: classic layout
      h+=`<div class="nc" onclick="openModal(${a.id})">
        <div class="nc-strip ${a.imp}"></div>
        <div class="nc-thumb">${thumbHtml(a)}</div>
        <div class="nc-body">
          <div class="nc-top"><span class="nc-cat ${catMap[a.cat]||'gen'}">${catLbl[a.cat]||esc(a.cat)}</span><span class="nc-reg ${isIN?'IN':'GL'}">${isIN?'🇮🇳 India':'🌐 Global'}</span></div>
          <div class="nc-title">${esc(a.title)}</div>
          <div class="nc-sum">${esc(a.sum)}</div>
          <div class="nc-meta"><span class="nc-src">${esc(a.src)}</span><span>· ${esc(a.time)}</span><span>· ${esc(a.co)}</span></div>
        </div>
        <div class="nc-right">
          <span class="imp-badge ${a.imp}">${impLbl(a.imp)}</span>
          <div class="nc-btns">${a.url?`<button class="btn-read" onclick="event.stopPropagation();window.open('${escAttr(a.url)}','_blank')">Read ↗</button>`:''}<button class="btn-bk ${saved?'saved':''}" onclick="event.stopPropagation();toggleBk(${a.id})">${saved?'✅':'🔖'}</button></div>
        </div>
      </div>`;
    }
  });
  h+='</div>';

  const pages=Array.from({length:total},(_,i)=>i+1);
  h+=`<div class="pag"><div class="pag-info">${filtered.length} articles · Page ${page} of ${total}</div><div class="pag-nums"><button class="pag-arrow" onclick="goPage(${page-1})" ${page<=1?'disabled':''}>← Prev</button>${pages.slice(Math.max(0,page-3),page+2).map(n=>`<button class="pag-n ${n===page?'on':''}" onclick="goPage(${n})">${n}</button>`).join('')}<button class="pag-arrow" onclick="goPage(${page+1})" ${page>=total?'disabled':''}>Next →</button></div></div>`;
  area.innerHTML=h;
}

function goPage(n){
  page=n;render();
  const fc=document.getElementById('feed-col');
  if(isMobile)window.scrollTo({top:0,behavior:'smooth'});
  else if(fc)fc.scrollTo({top:0,behavior:'smooth'});
}

// ─── SIGNALS ───
function updateSignals(){
  const total=filtered.length,india=filtered.filter(a=>a.reg==='India').length;
  const high=filtered.filter(a=>a.imp==='H').length,rich=filtered.filter(a=>a.img).length;
  const cos=new Set(filtered.map(a=>a.co)).size,srcs=new Set(filtered.map(a=>a.src)).size;
  // Desktop
  document.getElementById('sig-total').textContent=total;
  document.getElementById('sig-india').textContent=india;
  document.getElementById('sig-high').textContent=high;
  document.getElementById('sig-cos').textContent=cos;
  document.getElementById('sig-src').textContent=srcs;
  const h=filtered.filter(a=>a.imp==='H').length,m=filtered.filter(a=>a.imp==='M').length,l=filtered.filter(a=>a.imp==='L').length;
  document.getElementById('il-h').textContent=h;document.getElementById('il-m').textContent=m;document.getElementById('il-l').textContent=l;
  // Mobile ribbon
  document.getElementById('mob-sig-total').textContent=total;
  document.getElementById('mob-sig-rich').textContent=rich;
  document.getElementById('mob-sig-high').textContent=high;
  document.getElementById('mob-sig-events').textContent=Math.floor(total*0.15);// approx events
  document.getElementById('mob-sig-sources').textContent=srcs;
}

function mobStatClick(el,type){
  document.querySelectorAll('.mob-stat').forEach(e=>e.classList.remove('active'));
  el.classList.add('active');
  // Could filter by type in future
}

// ─── MOST MENTIONED ───
function updateMostMentioned(){
  const ct={};filtered.forEach(a=>{ct[a.co]=(ct[a.co]||0)+1;});
  const top=Object.entries(ct).sort((a,b)=>b[1]-a[1]).slice(0,7);
  const mx=top.length?top[0][1]:1;
  // Desktop sidebar
  const dEl=document.getElementById('mm-area');
  if(dEl)dEl.innerHTML=top.map(([co,n],i)=>`<div class="co-row" onclick="srch='${escAttr(co)}'.toLowerCase();document.getElementById('search-inp').value='${escAttr(co)}';page=1;render();"><div class="co-rank">${i+1}</div><div class="co-avatar">${companyLogoHtml(co,26)}</div><div class="co-info"><div class="co-name">${esc(co)}</div><div class="co-bar-bg"><div class="co-bar" style="width:${Math.round(n/mx*100)}%"></div></div></div><div class="co-n">${n}</div></div>`).join('');
  // Mobile Market Pulse list
  const mEl=document.getElementById('mob-mm-list');
  if(mEl)mEl.innerHTML=top.map(([co,n],i)=>`<div class="mm-item"><div class="mm-rank">${i+1}</div><div class="mm-avatar">${companyLogoHtml(co,34)}</div><div class="mm-info"><div class="mm-name">${esc(co)}</div><div class="mm-bar-bg"><div class="mm-bar" style="width:${Math.round(n/mx*100)}%"></div></div></div><div class="mm-count">${n}</div></div>`).join('');
}

// ─── INDIA PULSE ───
function updateIndiaPulse(){
  const ind=filtered.filter(a=>a.reg==='India');const total=filtered.length||1;
  const high=ind.filter(a=>a.imp==='H').length;
  const segCt={};ind.forEach(a=>{segCt[a.cat]=(segCt[a.cat]||0)+1;});const seg=Object.entries(segCt).sort((a,b)=>b[1]-a[1])[0];
  const coCt={};ind.forEach(a=>{coCt[a.co]=(coCt[a.co]||0)+1;});const topCo=Object.entries(coCt).sort((a,b)=>b[1]-a[1])[0];
  const share=Math.round(ind.length/total*100);
  // Desktop
  ['mp-total','mob-mp-total'].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=ind.length;});
  ['mp-share','mob-mp-share'].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=share+'%';});
  ['mp-high','mob-mp-high'].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=high;});
  ['mp-seg','mob-mp-seg'].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=seg?seg[0]:'—';});
  ['mp-top','mob-mp-top'].forEach(id=>{const e=document.getElementById(id);if(e)e.textContent=topCo?topCo[0]:'—';});
}

// ─── TRENDING FILTER ───
function filterByTrend(kw){
  srch=kw.toLowerCase();
  document.getElementById('search-inp').value=kw;
  switchMobView('news');
  page=1;render();
}

// ─── VIEW SWITCHING ───
function switchView(name,btn){
  // Desktop nav
  document.querySelectorAll('.nav-btn').forEach(b=>b.classList.remove('active'));
  if(btn)btn.classList.add('active');
  document.getElementById('view-news').style.display='none';
  document.getElementById('view-analytics').style.display='none';
  document.getElementById('view-bookmarks').style.display='none';
  document.getElementById('mob-view-market').style.display='none';
  if(name==='news'){document.getElementById('view-news').style.display='block';}
  else if(name==='analytics'){document.getElementById('view-analytics').style.display='block';renderAnalytics();}
  else if(name==='bookmarks'){document.getElementById('view-bookmarks').style.display='block';renderBookmarks();}
}

function switchMobView(name){
  mobCurrentView=name;
  // Reset all bottom nav
  ['bn-home','bn-news-tab','bn-market','bn-saved','bn-more'].forEach(id=>{
    const e=document.getElementById(id);if(e)e.classList.remove('active');
  });
  // Hide all views
  document.getElementById('view-news').style.display='none';
  document.getElementById('view-analytics').style.display='none';
  document.getElementById('view-bookmarks').style.display='none';
  document.getElementById('mob-view-market').style.display='none';

  if(name==='news'||name==='newsonly'){
    document.getElementById('view-news').style.display='block';
    document.getElementById(name==='newsonly'?'bn-news-tab':'bn-home').classList.add('active');
  } else if(name==='market'){
    document.getElementById('mob-view-market').style.display='block';
    document.getElementById('bn-market').classList.add('active');
    updateMostMentioned();updateIndiaPulse();updateSources();
  } else if(name==='bookmarks'){
    document.getElementById('view-bookmarks').style.display='block';
    document.getElementById('bn-saved').classList.add('active');
    renderBookmarks();
  } else if(name==='analytics'){
    document.getElementById('view-analytics').style.display='block';
    document.getElementById('bn-more').classList.add('active');
    renderAnalytics();
  }
  if(isMobile)window.scrollTo({top:0,behavior:'smooth'});
}

function openSearchFocus(){
  switchMobView('news');
  setTimeout(()=>document.getElementById('search-inp').focus(),200);
}

// ─── BOOKMARKS ───
function toggleBk(id){
  if(bookmarks.has(id)){bookmarks.delete(id);showToast('🗑️','Removed from saved');}
  else{bookmarks.add(id);showToast('🔖','Article saved');}
  saveBookmarks();updateBkBadge();render();renderFeat();
  if(document.getElementById('view-bookmarks').style.display!=='none')renderBookmarks();
}
function updateBkBadge(){
  const n=bookmarks.size;
  const bd=document.getElementById('bk-badge-desk');if(bd){bd.textContent=n||'';bd.style.display=n?'inline-flex':'none';}
  const bm=document.getElementById('bk-badge-mob');if(bm)bm.style.display=n?'block':'none';
  const bn=document.getElementById('bn-badge-dot');if(bn)bn.style.display=n?'block':'none';
}
function renderBookmarks(){
  const area=document.getElementById('bk-area');const saved=A.filter(a=>bookmarks.has(a.id));
  if(!saved.length){area.innerHTML='<div class="bk-empty"><div class="bk-empty-ico">🔖</div><div class="bk-empty-t">No saved articles</div><div class="bk-empty-s">Tap 🔖 on any article to save it here</div></div>';return;}
  let h=`<div class="bk-bar"><div class="bk-bar-t">${saved.length} Saved</div><button class="bk-clear" onclick="clearBk()">Clear All</button></div><div class="news-list" style="padding-top:16px">`;
  saved.forEach(a=>{
    h+=`<div class="nc" onclick="openModal(${a.id})">
      <div class="nc-strip ${a.imp}"></div>
      <div class="nc-thumb">${thumbHtml(a)}</div>
      <div style="flex:1;display:flex;flex-direction:column;min-width:0">
        <div class="nc-body"><div class="nc-top"><span class="nc-cat ${catMap[a.cat]||'gen'}">${catLbl[a.cat]||esc(a.cat)}</span></div><div class="nc-title">${esc(a.title)}</div><div class="nc-meta"><span class="nc-src">${esc(a.src)}</span><span>· ${esc(a.time)}</span></div></div>
        <div class="nc-right"><span class="imp-badge ${a.imp}">${impLbl(a.imp)}</span><button class="btn-bk saved" onclick="event.stopPropagation();toggleBk(${a.id})">✕</button></div>
      </div>
    </div>`;
  });
  area.innerHTML=h+'</div>';
}
function clearBk(){bookmarks.clear();saveBookmarks();updateBkBadge();renderBookmarks();render();showToast('🗑️','All bookmarks cleared');}

// ─── MODAL ───
function openModal(id){
  const a=A.find(x=>x.id===id);if(!a)return;
  const related=A.filter(x=>x.id!==id&&(x.cat===a.cat||x.reg===a.reg)).slice(0,4);
  const parts=a.sum.split(/[.!?]\s+/).filter(Boolean);
  const kps=[parts[0]||a.sum,parts[1]||''].filter(Boolean);
  const relHtml=related.map(r=>`<div class="rel-card" onclick="closeModal();setTimeout(()=>openModal(${r.id}),150)"><div class="rel-cat">${catLbl[r.cat]||esc(r.cat)}</div><div class="rel-title">${esc(r.title.length>70?r.title.slice(0,67)+'…':r.title)}</div><div class="rel-src">${esc(r.src)} · ${esc(r.time)}</div></div>`).join('');
  const impS=a.imp==='H'?'HIGH IMPACT':a.imp==='M'?'MED IMPACT':'LOW IMPACT';
  const headImg=a.img?`<img class="modal-img" src="${escAttr(a.img)}" alt="" onerror="this.remove()">`:'';
  document.getElementById('modal-inner').innerHTML=`
    <div class="modal-head">${headImg}
      <button class="modal-close-btn" onclick="closeModal()">✕</button>
      <div class="modal-mbadges">${a.imp==='H'?'<div class="feat-badge-break"><div class="feat-badge-dot"></div>BREAKING</div>':''}<span class="feat-badge-imp ${a.imp}">${impS}</span><span class="feat-badge-cat">${catLbl[a.cat]||esc(a.cat)}</span><span class="feat-badge-cat">${a.reg==='India'?'🇮🇳 India':'🌐 Global'}</span></div>
      <div class="modal-mtitle">${esc(a.title)}</div>
      <div class="modal-mmeta"><span class="modal-msrc">📡 ${esc(a.src)}</span><span>·</span><span>🕐 ${esc(a.time)}</span><span>·</span><span>🏢 ${esc(a.co)}</span></div>
    </div>
    <div class="modal-content">
      <div class="modal-sec-t">Summary</div><div class="modal-summary">${esc(a.sum)}</div>
      <div class="modal-sec-t">Key Takeaways</div><ul class="modal-kps">${kps.map(k=>`<li>${esc(k)}</li>`).join('')}</ul>
      <div class="modal-sec-t">Tags</div><div class="modal-tags"><span class="modal-tag">${esc(a.cat)}</span><span class="modal-tag">${esc(a.reg)}</span><span class="modal-tag">${esc(a.co)}</span></div>
      ${related.length?`<div class="modal-sec-t">Related Articles</div><div class="related-scroll">${relHtml}</div>`:''}
    </div>
    <div class="modal-foot">
      ${a.url?`<button class="modal-read-btn" onclick="window.open('${escAttr(a.url)}','_blank')">Read on ${esc(a.src)} ↗</button>`:'<span></span>'}
      <button class="modal-save-btn ${bookmarks.has(a.id)?'saved':''}" onclick="toggleBk(${a.id});this.classList.toggle('saved');this.textContent=bookmarks.has(${a.id})?'✅ Saved':'🔖 Save Article'">${bookmarks.has(a.id)?'✅ Saved':'🔖 Save Article'}</button>
    </div>`;
  document.getElementById('modal-mask').classList.add('open');
  document.body.style.overflow='hidden';
}
function closeModal(){document.getElementById('modal-mask').classList.remove('open');document.body.style.overflow='';}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape')closeModal();
  if(!document.getElementById('modal-mask').classList.contains('open')){if(e.key==='ArrowRight')featNav(1);if(e.key==='ArrowLeft')featNav(-1);}
});

// ─── ANALYTICS ───
function renderAnalytics(){
  const area=document.getElementById('analytics-area');if(!area)return;
  const catCt={};A.forEach(a=>{catCt[a.cat]=(catCt[a.cat]||0)+1;});
  const cats=Object.entries(catCt).sort((a,b)=>b[1]-a[1]);const mxC=Math.max(1,...cats.map(e=>e[1]));
  const catClrs={'DC Expansion':'#4B4480','AI / GPU':'#5C3D7A','Cloud':'#2A5C6A','Power':'#6A3D18','Cooling':'#285C42','Investment':'#6A5618','General':'#484840','M&A':'#5C2828'};
  const bars=cats.map(([c,n])=>`<div class="bcol"><div class="bfill" style="height:${Math.round(n/mxC*100)}%;background:${catClrs[c]||'#555'};opacity:.6" data-tip="${n}"></div><div class="blbl">${esc(c.replace(' / ','/'))}</div></div>`).join('');
  const india=A.filter(a=>a.reg==='India').length,glbl=A.length-india;
  const H=A.filter(a=>a.imp==='H').length,M=A.filter(a=>a.imp==='M').length,L=A.length-H-M;
  const srcCt={};A.forEach(a=>{srcCt[a.src]=(srcCt[a.src]||0)+1;});
  const srcs=Object.entries(srcCt).sort((a,b)=>b[1]-a[1]).slice(0,6);const mxS=Math.max(1,...srcs.map(e=>e[1]));
  const sparks=srcs.map(([s,n])=>`<div class="spark-row"><div class="spark-lbl" title="${escAttr(s)}">${esc(s)}</div><div class="spark-bg"><div class="spark-fill" style="width:${Math.round(n/mxS*100)}%"></div></div><div class="spark-v">${n}</div></div>`).join('');
  const tl=A.slice(0,7).map(a=>{const dc=a.imp==='H'?'var(--red)':a.imp==='M'?'var(--amber)':'var(--sage)';return`<div class="tl-item"><div class="tl-dot" style="border-color:${dc}"></div><div class="tl-body"><div class="tl-title">${esc(a.title.length>75?a.title.slice(0,72)+'…':a.title)}</div><div class="tl-meta">${esc(a.src)} · ${esc(a.time)}</div></div></div>`;}).join('');
  const T=Math.max(1,A.length);
  area.innerHTML=`
    <div style="padding:14px 16px 0;border-bottom:1px solid var(--b1);background:var(--card)">
      <div class="stat-row"><div class="stat-tile"><div class="stat-n">${A.length}</div><div class="stat-l">Total</div></div><div class="stat-tile"><div class="stat-n" style="color:var(--red)">${H}</div><div class="stat-l">High Impact</div></div><div class="stat-tile"><div class="stat-n" style="color:var(--sage)">${india}</div><div class="stat-l">India</div></div></div>
    </div>
    <div class="analytics-wrap">
      <div class="chart-card full"><div class="cc-title"><div class="cc-pip"></div>Articles by Category</div><div class="bar-chart">${bars}</div></div>
      <div class="chart-card"><div class="cc-title"><div class="cc-pip"></div>Regional Split</div><div class="donut-wrap">
        <svg viewBox="0 0 80 80" width="80" height="80"><circle cx="40" cy="40" r="30" fill="none" stroke="var(--b1)" stroke-width="14"/><circle cx="40" cy="40" r="30" fill="none" stroke="#2A5C6A" stroke-width="14" opacity=".55" stroke-dasharray="${glbl/T*188.5} 188.5" stroke-dashoffset="47" transform="rotate(-90 40 40)"/><circle cx="40" cy="40" r="30" fill="none" stroke="#6A5618" stroke-width="14" opacity=".55" stroke-dasharray="${india/T*188.5} 188.5" stroke-dashoffset="${47+glbl/T*188.5}" transform="rotate(-90 40 40)"/><text x="40" y="44" font-size="11" font-weight="700" text-anchor="middle" fill="var(--ink)">${A.length}</text></svg>
        <div class="donut-legend"><div class="dleg"><div class="dleg-pip" style="background:#2A5C6A;opacity:.6"></div>Global<div class="dleg-pct">${Math.round(glbl/T*100)}%</div></div><div class="dleg"><div class="dleg-pip" style="background:#6A5618;opacity:.6"></div>India<div class="dleg-pct">${Math.round(india/T*100)}%</div></div></div>
      </div></div>
      <div class="chart-card"><div class="cc-title"><div class="cc-pip"></div>Impact Distribution</div><div class="donut-wrap">
        <svg viewBox="0 0 80 80" width="80" height="80"><circle cx="40" cy="40" r="30" fill="none" stroke="var(--b1)" stroke-width="14"/><circle cx="40" cy="40" r="30" fill="none" stroke="var(--red)" stroke-width="14" opacity=".55" stroke-dasharray="${H/T*188.5} 188.5" stroke-dashoffset="47" transform="rotate(-90 40 40)"/><circle cx="40" cy="40" r="30" fill="none" stroke="var(--amber)" stroke-width="14" opacity=".5" stroke-dasharray="${M/T*188.5} 188.5" stroke-dashoffset="${47+H/T*188.5}" transform="rotate(-90 40 40)"/><circle cx="40" cy="40" r="30" fill="none" stroke="var(--sage)" stroke-width="14" opacity=".5" stroke-dasharray="${L/T*188.5} 188.5" stroke-dashoffset="${47+(H+M)/T*188.5}" transform="rotate(-90 40 40)"/></svg>
        <div class="donut-legend"><div class="dleg"><div class="dleg-pip" style="background:var(--red);opacity:.7"></div>HIGH<div class="dleg-pct">${H}</div></div><div class="dleg"><div class="dleg-pip" style="background:var(--amber);opacity:.65"></div>MED<div class="dleg-pct">${M}</div></div><div class="dleg"><div class="dleg-pip" style="background:var(--sage);opacity:.65"></div>LOW<div class="dleg-pct">${L}</div></div></div>
      </div></div>
      <div class="chart-card"><div class="cc-title"><div class="cc-pip"></div>Top Sources</div><div class="spark-list">${sparks}</div></div>
      <div class="chart-card"><div class="cc-title"><div class="cc-pip"></div>Recent Activity</div><div class="tl-list">${tl}</div></div>
    </div>`;
}

// ─── TOAST ───
let toastT;
function showToast(ico,msg){const t=document.getElementById('toast');t.querySelector('.toast-ico').textContent=ico;document.getElementById('toast-msg').textContent=msg;t.classList.add('show');clearTimeout(toastT);toastT=setTimeout(()=>t.classList.remove('show'),2400);}

// ─── APPLY INITIAL VIEW (from Company Analysis page nav) ───
// Reuses the exact same switchView()/switchMobView() functions the nav
// buttons call, so no client-side logic is duplicated. Runs once, right
// after the normal initial render/paint, and does nothing when the
// requested view is the default "news" tab.
function applyInitialView(view){
  if(!view || view==='news') return;
  if(isMobile){
    switchMobView(view);
  } else {
    const btn=document.querySelector(`.nav-btn[data-view="${view}"]`);
    switchView(view, btn);
  }
}

// ─── INIT ───
render();
updateBkBadge();
applyInitialView(INITIAL_VIEW);

// ─── HEIGHT SYNC (safety net on top of st.iframe's height="content") ───
// st.iframe measures content height itself, but this page keeps changing
// height AFTER that first measurement — thumbnail <img> tags load
// asynchronously, the ticker rail populates, render() repaints the feed —
// so the iframe can end up a bit short of the real content, and that
// leftover overflow shows up as its own scrollbar. We keep re-reporting
// the real height via the same message type Streamlit's own component
// runtime listens for, so it stays in sync as things settle.
function reportHeightToStreamlit(){
  try{
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height) + 4;
    window.parent.postMessage({type:'streamlit:setFrameHeight', height:h}, '*');
  }catch(e){/* not embedded — no-op */}
}
window.addEventListener('load', reportHeightToStreamlit);
window.addEventListener('resize', reportHeightToStreamlit);
if(window.ResizeObserver){
  new ResizeObserver(()=>reportHeightToStreamlit()).observe(document.body);
}
// Catches thumbnail/featured-card images that finish loading after the
// initial paint and quietly change layout height without a resize event.
document.querySelectorAll('img').forEach(img=>{
  if(!img.complete) img.addEventListener('load', reportHeightToStreamlit, {once:true});
});
setInterval(reportHeightToStreamlit, 800);
reportHeightToStreamlit();
</script>
</body>
</html>"""

logo_html = (f'<img src="data:image/png;base64,{LOGO_B64}" alt="Techno Digital">'
             if LOGO_B64 else '<span class="fallback">TD</span>')

mob_logo_html = (f'<img src="data:image/png;base64,{LOGO_B64}" alt="TD" style="height:32px;width:auto">'
                 if LOGO_B64 else '<div class="mob-logo-fb">TD</div>')

DASHBOARD_HTML = DASHBOARD_HTML.replace("__ARTICLES_JSON__", articles_json)
DASHBOARD_HTML = DASHBOARD_HTML.replace("__INITIAL_VIEW__", json.dumps(INITIAL_VIEW))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__LOGO_HTML__", logo_html)
DASHBOARD_HTML = DASHBOARD_HTML.replace("__MOB_LOGO__", mob_logo_html)

st.text_input("Bridge", key="dc_bridge", placeholder="__DC_BRIDGE__", label_visibility="collapsed")
components.html(DASHBOARD_HTML, height=900, scrolling=True)
