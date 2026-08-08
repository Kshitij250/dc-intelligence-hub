import os
import sys
import json
import base64

import streamlit as st
import markdown
import streamlit.components.v1 as components

# Ensure Services can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from Services.company_rag_service import (
    index_company_website,
    ask_company,
    generate_company_analysis,
)
from Services.company_analysis_store import (
    save_company_analysis,
    get_saved_analysis,
    get_recent_analyses,
)
from Services.article_service import get_dashboard_signal_stats
from Services.auth_service import require_login, logout
require_login()

st.set_page_config(
    page_title="Company Analysis · DC Intelligence Hub",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
#MainMenu, header, footer {visibility:hidden;}
.block-container {padding:0 !important; max-width:100% !important;}
[data-testid="stHeader"] {display:none;}
[data-testid="stAppViewContainer"] {background:#F6F5F2;}
iframe {width:100% !important; border: none;}
html, body, [data-testid="stAppViewContainer"], [data-testid="stMain"] {overflow-x:hidden !important;}
[data-testid="stMain"] {overflow-y:visible !important;}
[data-testid="stAppViewContainer"] > .main {overflow:visible !important;}
.main .block-container {overflow:visible !important;}

/* Hide the JS<->Python bridge input completely. It must stay in the DOM
   (Streamlit needs to mount it to receive events) but must be invisible
   and take no layout space. */
div[data-testid="stTextInput"]:has(input[placeholder="__CA_BRIDGE__"]) {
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
from Services.auth_service import logout

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@500;600&display=swap');

div[data-testid="stButton"]{
  position:fixed; top:10px; right:16px; z-index:99999; width:auto;
}
div[data-testid="stButton"] button{
  background:rgba(255,255,255,.08) !important;
  border:1px solid rgba(255,255,255,.2) !important;
  color:rgba(255,255,255,.8) !important;
  font-family:'Inter',sans-serif !important;
  font-size:11px !important; font-weight:600 !important;
  padding:6px 13px !important; border-radius:20px !important;
  box-shadow:0 2px 10px rgba(12,26,38,.3) !important;
  transition:all .18s !important;
}
div[data-testid="stButton"] button:hover{
  background:rgba(139,42,26,.4) !important;
  border-color:rgba(139,42,26,.7) !important;
  color:#FDE8E2 !important;
}
div[data-testid="stButton"] button p{
  color:inherit !important; font-weight:600 !important; margin:0 !important;
}
@media (max-width:600px){
  div[data-testid="stButton"]{ top:6px; right:8px; }
  div[data-testid="stButton"] button{
    font-size:9.5px !important; padding:5px 10px !important;
  }
}
</style>
""", unsafe_allow_html=True)

_uname = st.session_state.get("username", "")
if st.button(f"🚪 Logout{f' ({_uname})' if _uname else ''}", key="tdi_logout_btn"):
    logout()


# ─────────────────────────────────────────────────────────────
# WHY THIS FILE USES A HIDDEN st.text_input() AS ITS JS BRIDGE
# ─────────────────────────────────────────────────────────────
# The dashboard below renders inside an iframe via st.iframe().
# That iframe is sandboxed WITHOUT allow-top-navigation, so any attempt
# to do `top.location.href = ...` (the pattern Data_Center_News.py uses
# for its Refresh Now button) is silently blocked by the browser — the
# click does nothing, no console error. That was the root cause of
# "nothing happens when I click Analyze / Send".
#
# The sandbox DOES include allow-same-origin, so JS inside the iframe can
# still reach directly into window.parent.document. We keep a hidden,
# native st.text_input() in the real Streamlit app (outside the iframe).
# The iframe's JS writes into that input's DOM node using the native
# value setter (bypassing React's controlled-value guard), fires the
# events Streamlit's frontend listens for, then blurs it. Streamlit sees
# a normal widget change, updates st.session_state, and reruns the
# script — no navigation involved, so it works inside the sandbox.
# ─────────────────────────────────────────────────────────────


def get_logo_base64():
    here = os.path.dirname(__file__)
    candidates = [
        os.path.join(here, "assets", "techno_digital_logo.png"),
        os.path.join(here, "..", "assets", "techno_digital_logo.png"),
        os.path.join(os.getcwd(), "assets", "techno_digital_logo.png"),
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


def _safe_json(obj) -> str:
    """json.dumps that's safe to inline inside a <script> tag."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def _md(text) -> str:
    """Fresh Markdown converter per call — python-markdown's Markdown()
    object accumulates state across repeated .convert() calls on the
    same instance, which can corrupt later conversions if reused."""
    if not text:
        return ""
    return markdown.markdown(text)


# ─────────────────────────────────────────────────────────────
# 1. HANDLE ACTIONS COMING BACK FROM THE HTML (hidden-widget bridge)
# ─────────────────────────────────────────────────────────────
analysis_error = None  # surfaced in the dashboard instead of freezing it

if st.session_state.get("ca_bridge"):
    raw_bridge = st.session_state["ca_bridge"]
    # Consume it immediately so this action doesn't replay on the next rerun.
    del st.session_state["ca_bridge"]

    event_data = None
    try:
        event_data = json.loads(raw_bridge)
    except Exception:
        event_data = None

    if event_data:
        action = event_data.get("action")

        if action == "navigate_home":
            # Data_Center_News.py already reads this exact key
            # (st.session_state.pop("requested_view", "news")) and opens
            # the matching tab via applyInitialView(), so we just need
            # to stash which nav button was clicked before switching.
            requested_view = event_data.get("view", "news")
            if requested_view not in ("news", "analytics", "bookmarks"):
                requested_view = "news"
            st.session_state["requested_view"] = requested_view
            st.session_state["view_mode"] = "news_feed"
            st.rerun()

        elif action == "analyze":
            name = (event_data.get("name") or "").strip()
            url = (event_data.get("url") or "").strip()

            if not name or not url:
                analysis_error = "Please provide both a company name and website."
            else:
                try:
                    stats = index_company_website(name, url, re_index=True)
                    analysis = generate_company_analysis(name)
                    save_company_analysis(name, url, analysis, stats)
                    st.session_state.active_company = name
                except Exception as e:
                    # IMPORTANT: no st.stop() here. If we stop the script,
                    # execution never reaches st.iframe() at the
                    # bottom, so the dashboard iframe never re-renders and
                    # the processing panel appears to hang forever. We
                    # capture the error instead and let the script finish
                    # normally so the iframe repaints with the error state.
                    analysis_error = str(e)
                st.rerun()

        elif action == "chat":
            q = (event_data.get("q") or "").strip()
            co = event_data.get("co")

            if q and co:
                chat_key = f"chat_{co}"
                st.session_state.setdefault(chat_key, [])
                st.session_state[chat_key].append({"role": "user", "content": q})

                with st.spinner(f"Asking AI about {co}..."):
                    try:
                        ans = ask_company(co, q, chat_history=st.session_state[chat_key])
                    except Exception as e:
                        # ask_company() already handles Groq's per-model daily
                        # rate limits internally (falls back across models,
                        # then to a raw-excerpt answer), so anything that
                        # still raises here is a genuine failure (network,
                        # missing index, etc.) rather than a quota issue.
                        err_str = str(e)
                        if "429" in err_str or "rate_limit" in err_str.lower():
                            ans = "⚠️ The AI is temporarily at its daily usage limit. Please try again in a few minutes."
                        else:
                            ans = f"Sorry, I couldn't get an answer ({err_str})."

                st.session_state[chat_key].append({"role": "assistant", "content": ans})
                st.session_state.active_company = co
                st.rerun()


# ─────────────────────────────────────────────────────────────
# 2. DATA PREPARATION
# ─────────────────────────────────────────────────────────────
recent_records = get_recent_analyses(limit=10)

# Same 5 headline numbers as the News Feed page's signal bar (Articles /
# India Stories / High Impact / Entities / Sources), computed via the
# shared Services.article_service.get_dashboard_signal_stats() so this
# header can never show a stale/hardcoded snapshot that drifts from the
# real DB. Cached briefly since chat/analyze actions rerun this whole
# script far more often than the underlying article count actually changes.
@st.cache_data(ttl=120, show_spinner=False)
def _cached_signal_stats():
    return get_dashboard_signal_stats()

signal_stats = _cached_signal_stats()
companies_js_dict = {}

for record in recent_records:
    comp_name = record["name"]
    saved = get_saved_analysis(comp_name)
    if not saved:
        continue

    analysis = saved.get("analysis", {})
    facts = analysis.get("facts", {})

    domain = record["url"].replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]

    companies_js_dict[comp_name] = {
        "name": comp_name,
        "domain": domain,
        "icon": "🏢",
        "description": _md(analysis.get("overview", "No overview available.")),
        "industry": facts.get("industry") or "—",
        "founded": facts.get("founded_year") or "—",
        "hq": facts.get("headquarters") or "—",
        "employees": facts.get("employee_count") or "—",
        "highlights": facts.get("key_highlights") or [],
        "factsSources": facts.get("facts_sources") or {},
        # Populated only for companies listed on NSE/BSE (screener.in
        # coverage); {} for private/unlisted companies, in which case the
        # hover tooltip below just doesn't render. See
        # Services/company_rag_service.py::get_screener_financials().
        "screenerFinancials": facts.get("screener_financials") or {},
        "stats": {
            "revenue": facts.get("revenue") or "Not disclosed",
            "opIncome": facts.get("operating_income") or "Not disclosed",
            "netIncome": facts.get("net_income") or "Not disclosed",
            "marketCap": facts.get("market_cap") or "Not disclosed",
            "presence": facts.get("global_presence") or "—"
        },
        "products_text": _md(analysis.get("products")),
        "strategy_text": _md(analysis.get("strategy")),
        "keyFacts_text": _md(analysis.get("key_facts")),
        "news_text": _md(analysis.get("recent_news")),
        "financial_text": _md(analysis.get("financial_signals")),
        "sustainability_text": _md(analysis.get("sustainability"))
    }

active_company = st.session_state.get("active_company", "")
if active_company not in companies_js_dict and companies_js_dict:
    active_company = list(companies_js_dict.keys())[0]

chat_html = ""
if active_company:
    for msg in st.session_state.get(f"chat_{active_company}", []):
        role_cls = "user" if msg["role"] == "user" else "assistant"
        clean_content = markdown.markdown(msg["content"]).replace("<p>", "").replace("</p>", "")
        chat_html += f"<div class='msg {role_cls}'>{clean_content}</div>"


# ─────────────────────────────────────────────────────────────
# 3. DASHBOARD HTML
# ─────────────────────────────────────────────────────────────
DASHBOARD_HTML = r"""
<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0"><title>Company Analysis</title><link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Sora:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet"><style>*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}:root{  --ink:#0C1A26;--ink2:#1E2F3D;--yellow:#FFB300;--yellow-lt:#FFC940;--yellow-dk:#D49200;  --page:#F6F5F2;--card:#FFFFFF;--card2:#FAFAF8;--panel:#F2F1EE;  --t1:#0C1A26;--t2:#3A4D5C;--t3:#6B7E8D;--t4:#9AAAB6;  --b1:#E4E2DC;--b2:#D0CEC7;  --red:#8B2A1A;--red-bg:#FBF1EE;--red-bd:#DFBDB4;  --amber:#7A5200;--amber-bg:#FBF7ED;--amber-bd:#D9C98A;  --sage:#2E5C45;--sage-bg:#EDF4F0;--sage-bd:#A8CABB;  --violet:#7C6FE0;--violet-bg:#F1EFFC;--violet-bd:#C9BFF7;  --s1:0 1px 3px rgba(12,26,38,.06);--s2:0 4px 16px rgba(12,26,38,.09);--s3:0 12px 36px rgba(12,26,38,.13);  --nav-h:60px;}html,body{height:100%}body{font-family:'Inter',sans-serif;background:var(--page);color:var(--t1);-webkit-font-smoothing:antialiased;overflow-x:hidden;min-height:100vh;display:flex;flex-direction:column}.mob-header{display:none}.mob-stats{display:none}button{font:inherit}
@media (max-width:768px){
  .desktop-ticker{display:none}
  .desktop-header{display:none}
  .desktop-signal{display:none}
  .mob-header{display:flex}
  .mob-stats{display:flex}
}
.desktop-ticker{height:30px;background:var(--ink);display:flex;align-items:center;overflow:hidden;position:relative;z-index:400;flex-shrink:0}.ticker-lbl{background:var(--yellow);color:var(--ink);font-family:'JetBrains Mono',monospace;font-size:8.5px;font-weight:600;letter-spacing:.14em;height:100%;display:flex;align-items:center;padding:0 18px 0 14px;flex-shrink:0;clip-path:polygon(0 0,calc(100% - 10px) 0,100% 50%,calc(100% - 10px) 100%,0 100%);text-transform:uppercase;gap:6px}.ticker-railwrap{flex:1;height:100%;overflow:hidden;display:flex;align-items:center}.tk-dot{width:5px;height:5px;background:var(--ink);border-radius:50%;animation:pulse 1.2s ease infinite}@keyframes pulse{0%,100%{opacity:1}50%{opacity:.2}}.ticker-rail{display:flex;animation:rail 60s linear infinite;white-space:nowrap;align-items:center}.ticker-rail:hover{animation-play-state:paused}.ti{font-family:'JetBrains Mono',monospace;font-size:10.5px;color:rgba(255,255,255,.62);padding:0 30px;border-right:1px solid rgba(255,255,255,.07);display:flex;align-items:center;gap:10px;cursor:pointer}.ti b{color:rgba(255,255,255,.85);font-weight:500}.ti-badge{font-size:7.5px;font-weight:700;padding:2px 7px;border-radius:3px;letter-spacing:.07em;font-family:'JetBrains Mono',monospace}.ti-H{background:rgba(139,42,26,.3);color:#E8A090;border:1px solid rgba(139,42,26,.45)}.ti-M{background:rgba(122,82,0,.28);color:#D4BE70;border:1px solid rgba(122,82,0,.42)}.ti-L{background:rgba(46,92,69,.28);color:#8FCAB0;border:1px solid rgba(46,92,69,.42)}@keyframes rail{0%{transform:translateX(0)}100%{transform:translateX(-50%)}}
.desktop-header{background:var(--ink);height:56px;display:flex;align-items:center;justify-content:space-between;padding:0 24px;z-index:300;border-bottom:1px solid rgba(255,255,255,.06);flex-shrink:0}.brand{display:flex;align-items:center;gap:16px}.brand-logo{background:transparent;border-radius:0;padding:0;line-height:1;display:flex;align-items:center;font-size:14px;font-weight:800;color:var(--ink)}.brand-logo img{height:95px;width:auto;display:block}.brand-logo.fallback{background:var(--yellow);padding:7px 10px;border-radius:6px}.brand-sep{width:1px;height:28px;background:rgba(255,255,255,.12)}.brand-title{font-family:'Sora',sans-serif;font-size:13px;font-weight:700;color:#fff;line-height:1}.brand-sub{font-size:9px;color:rgba(255,255,255,.35);margin-top:3px;letter-spacing:.1em;text-transform:uppercase}.hdr-nav{display:flex;align-items:center;gap:2px}.nav-btn{font-family:'Inter',sans-serif;font-size:12px;font-weight:500;color:rgba(255,255,255,.45);background:transparent;border:none;padding:6px 14px;border-radius:6px;cursor:pointer;transition:all .18s;display:flex;align-items:center;gap:6px;position:relative;text-decoration:none}.nav-btn:hover{color:rgba(255,255,255,.8);background:rgba(255,255,255,.06)}.nav-btn.active{color:#fff;background:rgba(255,255,255,.1)}.nb-badge{position:absolute;top:3px;right:8px;background:var(--yellow);color:var(--ink);font-size:8px;font-weight:700;min-width:14px;height:14px;border-radius:7px;display:none;align-items:center;justify-content:center;font-family:'JetBrains Mono',monospace;padding:0 3px}.hdr-right{display:flex;align-items:center;gap:12px}.live-chip{display:flex;align-items:center;gap:7px;background:rgba(46,92,69,.22);border:1px solid rgba(46,92,69,.45);border-radius:20px;padding:5px 13px;font-family:'JetBrains Mono',monospace;font-size:9.5px;font-weight:600;color:#8FCAB0;letter-spacing:.08em}.live-dot{width:6px;height:6px;background:#5ABF8A;border-radius:50%;animation:livepulse 1.8s ease infinite}@keyframes livepulse{0%,100%{box-shadow:0 0 0 0 rgba(90,191,138,.5)}60%{box-shadow:0 0 0 5px rgba(90,191,138,0)}}.hdr-time{font-family:'JetBrains Mono',monospace;font-size:9px;color:rgba(255,255,255,.3);text-align:right;line-height:1.7}
.desktop-signal{background:var(--ink2);border-bottom:1px solid rgba(255,255,255,.06);padding:0 24px;height:46px;display:flex;align-items:center;overflow-x:auto;flex-shrink:0}.desktop-signal::-webkit-scrollbar{display:none}.sig-chip{display:flex;align-items:center;gap:10px;padding:0 20px;border-right:1px solid rgba(255,255,255,.06);flex-shrink:0;height:100%}.sig-chip:first-child{padding-left:0}.sig-icon{font-size:14px;opacity:.8}.sig-val{font-family:'JetBrains Mono',monospace;font-size:15px;font-weight:600;color:#fff;line-height:1}.sig-lbl{font-size:9px;color:rgba(255,255,255,.35);margin-top:2px;letter-spacing:.06em;text-transform:uppercase}.sig-delta{font-family:'JetBrains Mono',monospace;font-size:9px;margin-top:2px}.sig-up{color:#8FCAB0}.sig-warn{color:#E8A090}.sig-neu{color:rgba(255,255,255,.4)}.sig-spacer{flex:1}.sig-analysis-btn{display:flex;align-items:center;gap:10px;padding:6px 16px;border-radius:9px;border:1.5px solid rgba(139,124,224,.55);background:rgba(124,111,224,.14);cursor:pointer;transition:all .18s;flex-shrink:0;margin-left:auto;text-decoration:none}.sig-analysis-btn:hover{background:rgba(124,111,224,.24);border-color:rgba(139,124,224,.85)}.sig-analysis-btn.current{background:rgba(124,111,224,.28);border-color:rgba(139,124,224,.9)}.sig-analysis-ico{width:26px;height:26px;border-radius:6px;background:rgba(124,111,224,.3);display:flex;align-items:center;justify-content:center;font-size:13px;flex-shrink:0}.sig-analysis-txt{display:flex;flex-direction:column;line-height:1.25}.sig-analysis-t{font-family:'Sora',sans-serif;font-size:11.5px;font-weight:700;color:#E4DFFA;display:flex;align-items:center;gap:5px}.sig-analysis-s{font-size:9px;color:rgba(228,223,250,.55)}
.mob-header{background:var(--ink);padding:0 14px;min-height:52px;align-items:center;justify-content:space-between;flex-shrink:0;z-index:300;position:sticky;top:0;gap:10px;flex-wrap:wrap;padding-top:8px;padding-bottom:8px}.mob-brand{display:flex;align-items:center;gap:9px;min-width:0}.mob-logo-wrap{display:flex;align-items:center;flex-shrink:0}.mob-logo-wrap img{height:28px;width:auto;display:block}.mob-logo-wrap .fallback{background:var(--yellow);color:var(--ink);font-size:11px;font-weight:800;padding:5px 8px;border-radius:5px}.mob-brand-name{font-family:'Sora',sans-serif;font-size:12.5px;font-weight:700;color:#fff;line-height:1.25;white-space:nowrap}.mob-brand-sub{font-size:8.5px;color:rgba(255,255,255,.4);line-height:1}.mob-header-right{display:flex;align-items:center;gap:7px;flex-shrink:0}.mob-icon-btn{width:32px;height:32px;border-radius:50%;background:rgba(255,255,255,.08);border:none;color:rgba(255,255,255,.75);font-size:14px;display:flex;align-items:center;justify-content:center;cursor:pointer;transition:all .18s;text-decoration:none;flex-shrink:0}.mob-icon-btn:hover,.mob-icon-btn:active{background:rgba(255,255,255,.16)}.mob-live-pill{display:flex;align-items:center;gap:5px;background:rgba(46,92,69,.28);border:1px solid rgba(46,92,69,.5);border-radius:12px;padding:4px 9px;font-family:'JetBrains Mono',monospace;font-size:8px;font-weight:700;color:#8FCAB0;letter-spacing:.06em;flex-shrink:0}.mob-live-dot{width:5px;height:5px;background:#5ABF8A;border-radius:50%;animation:livepulse 1.8s ease infinite}
.mob-stats{background:var(--ink2);overflow-x:auto;-webkit-overflow-scrolling:touch;flex-shrink:0;border-bottom:1px solid rgba(255,255,255,.06)}.mob-stats::-webkit-scrollbar{display:none}.mob-stat{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:9px 16px;border-right:1px solid rgba(255,255,255,.06);min-width:74px}.mob-stat:last-child{border-right:none}.mob-stat-val{font-family:'JetBrains Mono',monospace;font-size:16px;font-weight:700;color:#fff;line-height:1}.mob-stat-lbl{font-size:8px;color:rgba(255,255,255,.4);text-transform:uppercase;letter-spacing:.05em;margin-top:3px;text-align:center;line-height:1.3;white-space:nowrap}.mob-stat-analysis{background:rgba(124,111,224,.22);border-left:1px solid rgba(124,111,224,.4)}.mob-stat-analysis .mob-stat-val{color:#C9BFF7}.mob-stat-analysis .mob-stat-lbl{color:#E4DFFA}
.page-wrap{flex:1;padding:22px 24px 0;max-width:1440px;width:100%;margin:0 auto}.crumb{display:flex;align-items:center;gap:8px;font-size:12.5px;font-weight:600;color:var(--t3);cursor:pointer;width:fit-content;margin-bottom:14px;text-decoration:none;transition:color .15s}.crumb:hover{color:var(--t1)}
.search-card{background:var(--card);border:1px solid var(--b1);border-radius:14px;padding:20px 22px;box-shadow:var(--s1);margin-bottom:18px}.search-grid{display:grid;grid-template-columns:1fr 1fr auto;gap:14px;align-items:end}.field label{display:block;font-size:11.5px;font-weight:700;color:var(--t2);margin-bottom:6px}.field label .req{color:var(--red)}.field input{width:100%;background:var(--panel);border:1.5px solid var(--b1);border-radius:9px;padding:11px 14px;font-size:13px;color:var(--t1);font-family:'Inter',sans-serif;transition:all .18s}.field input::placeholder{color:var(--t4)}.field input:focus{outline:none;border-color:var(--ink);background:#fff;box-shadow:0 0 0 3px rgba(12,26,38,.07)}.field input:disabled{opacity:.6;cursor:not-allowed}.btn-analyze{background:var(--yellow);color:var(--ink);border:none;font-family:'Sora',sans-serif;font-size:13.5px;font-weight:700;padding:12px 22px;border-radius:9px;cursor:pointer;display:flex;align-items:center;gap:8px;white-space:nowrap;transition:all .18s}.btn-analyze:hover:not(:disabled){background:var(--yellow-lt);transform:translateY(-1px)}.btn-analyze:active:not(:disabled){transform:translateY(0)}.btn-analyze:disabled{opacity:.7;cursor:wait}.search-hint{margin-top:12px;font-size:11.5px;color:var(--t3);display:flex;align-items:center;gap:6px}.search-error{margin-top:10px;font-size:11.5px;color:var(--red);background:var(--red-bg);border:1px solid var(--red-bd);border-radius:8px;padding:8px 12px;display:none}.search-error.show{display:block}
.processing-panel{background:var(--card);border:1px solid var(--b1);border-radius:14px;padding:26px 26px 20px;box-shadow:var(--s1);margin-bottom:18px;display:none}
.proc-hd{margin-bottom:18px}
.proc-hd-t{font-family:'Sora',sans-serif;font-size:15px;font-weight:700;color:var(--t1)}
.proc-hd-s{font-size:11.5px;color:var(--t3);margin-top:3px}
.proc-error{display:none;margin-top:14px;font-size:12px;color:var(--red);background:var(--red-bg);border:1px solid var(--red-bd);border-radius:8px;padding:10px 13px}
.proc-error.show{display:block}
.proc-steps{display:flex;flex-direction:column;gap:2px}
.proc-step{display:flex;align-items:center;gap:12px;padding:11px 6px;border-radius:9px;transition:background .2s}
.proc-step.active{background:rgba(255,179,0,.08)}
.proc-ico{width:32px;height:32px;border-radius:9px;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;font-size:14px;flex-shrink:0;transition:all .25s}
.proc-step.done .proc-ico{background:var(--sage-bg);border-color:var(--sage-bd);color:var(--sage)}
.proc-step.active .proc-ico{background:var(--yellow);border-color:var(--yellow-dk);color:var(--ink)}
.proc-txt{flex:1}
.proc-title{font-size:13px;font-weight:600;color:var(--t1)}
.proc-sub{font-size:11px;color:var(--t3);margin-top:1px}
.proc-spin{width:14px;height:14px;border-radius:50%;border:2px solid var(--b2);border-top-color:var(--yellow-dk);animation:procspin .7s linear infinite;flex-shrink:0;display:none}
.proc-step.active .proc-spin{display:block}
.proc-step.done .proc-title::after{content:' ✓';color:var(--sage)}
@keyframes procspin{to{transform:rotate(360deg)}}
.tabs-row{display:flex;gap:4px;border-bottom:1.5px solid var(--b1);margin-bottom:18px;overflow-x:auto;-webkit-overflow-scrolling:touch}.tabs-row::-webkit-scrollbar{display:none}.tab-btn{background:transparent;border:none;font-family:'Inter',sans-serif;font-size:13px;font-weight:600;color:var(--t3);padding:11px 16px;cursor:pointer;white-space:nowrap;border-bottom:2.5px solid transparent;transition:all .15s;flex-shrink:0}.tab-btn:hover{color:var(--t1);background:rgba(12,26,38,.03)}.tab-btn.active{color:var(--t1);border-bottom-color:var(--yellow)}.tab-btn:disabled{opacity:.4;cursor:not-allowed}.tab-btn:disabled:hover{color:var(--t3);background:transparent}
.content-grid{display:grid;grid-template-columns:1fr 340px;gap:18px;padding-bottom:24px}
.card{background:var(--card);border:1px solid var(--b1);border-radius:14px;padding:22px;box-shadow:var(--s1)}.card + .card{margin-top:18px}.card-title{font-family:'Sora',sans-serif;font-size:14px;font-weight:700;color:var(--t1);margin-bottom:14px}
.overview-top{display:grid;grid-template-columns:1.3fr 1fr;gap:20px}.co-desc p{font-size:13px;line-height:1.7;color:var(--t2);margin-bottom:16px}.co-brand{display:flex;align-items:center;gap:10px;margin-bottom:6px}.co-logo-box{width:30px;height:30px;border-radius:8px;background:var(--panel);border:1px solid var(--b1);display:flex;align-items:center;justify-content:center;overflow:hidden;flex-shrink:0}.co-logo-box img{width:100%;height:100%;object-fit:contain;padding:3px}.co-brand-name{font-family:'Sora',sans-serif;font-size:16px;font-weight:700;color:var(--t1)}.co-link{font-size:12px;color:var(--t3);text-decoration:none;transition:color .15s}.co-link:hover{color:var(--t1)}.info-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px}.info-item{display:flex;align-items:center;gap:10px}.info-ico{width:34px;height:34px;border-radius:9px;background:var(--panel);display:flex;align-items:center;justify-content:center;font-size:15px;flex-shrink:0}.info-lbl{font-size:10.5px;color:var(--t3);text-transform:uppercase;letter-spacing:.04em}.info-val{font-size:12.5px;font-weight:700;color:var(--t1);margin-top:1px}
.highlight-item{display:flex;align-items:center;gap:9px;font-size:12.5px;color:var(--t2);padding:8px 0;border-bottom:1px solid var(--b1)}.highlight-item:last-child{border-bottom:none}.hl-check{color:var(--sage);font-size:13px;flex-shrink:0}
.stat-cards-row{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-top:18px}.stat-card{background:var(--card2);border:1px solid var(--b1);border-radius:12px;padding:14px;transition:all .18s;cursor:default}.stat-card:hover{border-color:var(--b2);box-shadow:var(--s1);transform:translateY(-1px)}.stat-ico{width:30px;height:30px;border-radius:8px;background:var(--panel);display:flex;align-items:center;justify-content:center;font-size:13px;margin-bottom:10px}.stat-lbl{font-size:11px;color:var(--t3);margin-bottom:4px}.stat-val{font-family:'JetBrains Mono',monospace;font-size:18px;font-weight:700;color:var(--t1)}.stat-delta{font-size:10.5px;color:var(--sage);font-weight:600;margin-top:3px}
.how-steps{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;align-items:start;position:relative}.step{display:flex;gap:12px;align-items:flex-start}.step-ico{width:44px;height:44px;border-radius:11px;background:var(--violet-bg);color:var(--violet);display:flex;align-items:center;justify-content:center;font-size:17px;flex-shrink:0}.step-num{font-size:9px;font-weight:700;color:var(--violet);letter-spacing:.06em}.step-title{font-size:12.5px;font-weight:700;color:var(--t1);margin:2px 0 3px}.step-desc{font-size:11px;color:var(--t3);line-height:1.5}.step-arrow{position:absolute;top:22px;right:-9px;color:var(--t4);font-size:14px}
.md-container {font-size:13px; line-height:1.6; color:var(--t2);}
.md-container h3, .md-container h4 { color: var(--t1); margin-top: 14px; margin-bottom: 6px; }
.md-container p { margin-bottom: 12px; }
.md-container ul, .md-container ol { padding-left: 20px; margin-bottom: 12px; }
.empty-state{text-align:center;padding:40px 20px;color:var(--t3)}.empty-ico{font-size:28px;margin-bottom:10px}.empty-title{font-size:13px;font-weight:700;color:var(--t2);margin-bottom:4px}.empty-desc{font-size:12px;color:var(--t3)}
.chat-panel{display:flex;flex-direction:column}.chat-hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:4px}.chat-hd-l{display:flex;align-items:center;gap:8px}.chat-badge{background:var(--violet-bg);color:var(--violet);font-size:9.5px;font-weight:700;padding:3px 8px;border-radius:20px;letter-spacing:.02em}.chat-sub{font-size:11.5px;color:var(--t3);margin:8px 0 12px}.chat-log{max-height:260px;overflow-y:auto;margin-bottom:12px;display:flex;flex-direction:column;gap:8px;padding-right:2px}.chat-log:empty{display:none}.msg{max-width:92%;font-size:12px;line-height:1.55;padding:9px 12px;border-radius:11px}.msg.user{align-self:flex-end;background:var(--ink);color:#fff;border-bottom-right-radius:3px}.msg.assistant{align-self:flex-start;background:var(--panel);color:var(--t1);border-bottom-left-radius:3px}.msg.typing{color:var(--t3);font-style:italic}.q-chip{display:block;width:100%;text-align:left;background:var(--panel);border:1px solid var(--b1);border-radius:9px;padding:10px 12px;font-size:12px;color:var(--t2);font-family:'Inter',sans-serif;cursor:pointer;margin-bottom:8px;transition:all .15s}.q-chip:hover{border-color:var(--ink);background:#fff;color:var(--t1)}.q-chip:disabled{opacity:.5;cursor:not-allowed}.chat-input-row{display:flex;gap:8px;margin-top:6px}.chat-input-row input{flex:1;min-width:0;background:var(--panel);border:1.5px solid var(--b1);border-radius:9px;padding:10px 12px;font-size:12.5px;font-family:'Inter',sans-serif;transition:all .15s}.chat-input-row input:focus{outline:none;border-color:var(--ink);background:#fff}.chat-send{width:38px;height:38px;border-radius:9px;background:var(--ink);color:#fff;border:none;display:flex;align-items:center;justify-content:center;cursor:pointer;flex-shrink:0;transition:all .15s}.chat-send:hover:not(:disabled){background:var(--ink2)}.chat-send:disabled{opacity:.5;cursor:not-allowed}
.recent-hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}.recent-hd a{font-size:11.5px;color:var(--t3);text-decoration:none;font-weight:600;transition:color .15s}.recent-hd a:hover{color:var(--t1)}.recent-item{display:flex;align-items:center;gap:11px;padding:10px 6px;margin:0 -6px;border-bottom:1px solid var(--b1);cursor:pointer;border-radius:8px;transition:background .15s}.recent-item:hover{background:var(--card2)}.recent-item:last-child{border-bottom:none}.recent-item.active{background:var(--violet-bg)}.recent-ico{width:34px;height:34px;border-radius:9px;background:var(--violet-bg);display:flex;align-items:center;justify-content:center;font-size:14px;flex-shrink:0;overflow:hidden}.recent-ico img{width:100%;height:100%;object-fit:contain;padding:4px}.recent-name{font-size:12.5px;font-weight:700;color:var(--t1)}.recent-url{font-size:11px;color:var(--t3)}.recent-time{font-size:10px;color:var(--t4);margin-left:auto;text-align:right;white-space:nowrap}
.footer-bar{margin-top:auto;background:var(--card2);border-top:1px solid var(--b1);padding:11px 24px;display:flex;align-items:center;justify-content:space-between;font-size:11px;color:var(--t3);flex-wrap:wrap;gap:8px}.footer-refresh{display:flex;align-items:center;gap:14px}.btn-refresh{background:var(--card);border:1.5px solid var(--b2);border-radius:8px;padding:6px 12px;font-size:11.5px;font-weight:600;color:var(--t2);cursor:pointer;display:flex;align-items:center;gap:6px;transition:all .15s}.btn-refresh:hover{border-color:var(--ink);color:var(--t1)}

/* ═══ FINANCIAL HOVER TOOLTIP (screener.in insight card) ═══ */
.fin-hoverable{position:relative}
.fin-hoverable::after{content:'📊 hover for details';position:absolute;bottom:-16px;left:0;right:0;text-align:center;font-size:8.5px;color:var(--violet);opacity:0;transition:opacity .15s;pointer-events:none;font-weight:600;letter-spacing:.02em}
.fin-hoverable.has-data:hover::after{opacity:1}
.fin-hoverable.has-data{cursor:help}
.fin-tooltip{position:fixed;z-index:3000;width:420px;max-width:92vw;background:var(--ink);color:#fff;border-radius:12px;box-shadow:var(--s3);padding:16px 18px;opacity:0;transform:translateY(6px);pointer-events:none;transition:opacity .15s,transform .15s;font-family:'Inter',sans-serif}
.fin-tooltip.show{opacity:1;transform:translateY(0);pointer-events:auto}
.fin-tt-hd{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;padding-bottom:9px;border-bottom:1px solid rgba(255,255,255,.12)}
.fin-tt-title{font-family:'Sora',sans-serif;font-size:12px;font-weight:700;display:flex;align-items:center;gap:6px}
.fin-tt-src{font-size:9px;color:rgba(255,255,255,.4);font-family:'JetBrains Mono',monospace}
.fin-tt-ratios{display:grid;grid-template-columns:1fr 1fr;gap:6px 14px;margin-bottom:12px}
.fin-tt-ratio{display:flex;justify-content:space-between;gap:8px;font-size:11px}
.fin-tt-ratio .k{color:rgba(255,255,255,.55)}
.fin-tt-ratio .v{font-family:'JetBrains Mono',monospace;font-weight:600;color:var(--yellow-lt);white-space:nowrap}
.fin-tt-sec-t{font-size:9px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:rgba(255,255,255,.4);margin:10px 0 6px}
.fin-tt-table{width:100%;border-collapse:collapse;font-size:10px}
.fin-tt-table th{text-align:right;font-weight:600;color:rgba(255,255,255,.45);padding:3px 6px;font-family:'JetBrains Mono',monospace;font-size:9px}
.fin-tt-table th:first-child{text-align:left}
.fin-tt-table td{text-align:right;padding:3px 6px;color:rgba(255,255,255,.85);font-family:'JetBrains Mono',monospace;border-top:1px solid rgba(255,255,255,.07)}
.fin-tt-table td:first-child{text-align:left;color:rgba(255,255,255,.6);font-family:'Inter',sans-serif}
.fin-tt-empty{font-size:11px;color:rgba(255,255,255,.5);font-style:italic}
.fin-tt-foot{margin-top:10px;font-size:9.5px;color:rgba(255,255,255,.35)}
.fin-tt-close{display:none}
@media (max-width:1000px){  .content-grid{grid-template-columns:1fr}  .overview-top{grid-template-columns:1fr}  .stat-cards-row{grid-template-columns:repeat(2,1fr)}  .how-steps{grid-template-columns:1fr}  .step-arrow{display:none}  .search-grid{grid-template-columns:1fr}  .kv-grid{grid-template-columns:1fr}}
@media (max-width:768px){
  .page-wrap{padding:14px 14px 0}
  .crumb{font-size:12px;margin-bottom:12px}
  .search-card{padding:16px}
  .search-grid{gap:12px}
  .field input{padding:12px 13px;font-size:16px}
  .btn-analyze{width:100%;justify-content:center;padding:13px 22px;font-size:13px}
  .search-hint{font-size:10.5px;line-height:1.5}
  .processing-panel{padding:18px 16px 16px}
  .proc-hd-t{font-size:14px}
  .proc-title{font-size:12.5px}
  .proc-sub{font-size:10.5px}
  .tabs-row{margin-bottom:14px}
  .tab-btn{padding:10px 13px;font-size:12px}
  .card{padding:16px}
  .card-title{font-size:13px}
  .co-brand-name{font-size:15px}
  .info-grid{gap:10px}
  .stat-cards-row{grid-template-columns:repeat(2,1fr);gap:8px}
  .stat-card{padding:12px}
  .stat-val{font-size:16px}
  .how-steps{gap:16px}
  .fin-tooltip{width:92vw;left:4vw !important;right:4vw;max-height:80vh;overflow-y:auto}
  .fin-hoverable.has-data::after{content:'📊 tap for details'}
  .fin-tt-close{display:block;position:absolute;top:10px;right:12px;background:rgba(255,255,255,.1);border:none;color:#fff;width:24px;height:24px;border-radius:50%;font-size:13px;cursor:pointer}
  .footer-bar{padding:10px 14px;flex-direction:column;align-items:flex-start;gap:6px}
  .chat-log{max-height:220px}
}
@media (max-width:480px){
  .stat-cards-row{grid-template-columns:1fr}
  .info-grid{grid-template-columns:1fr 1fr}
  .mob-brand-name{max-width:120px;overflow:hidden;text-overflow:ellipsis}
  .mob-header{gap:6px}
  .mob-icon-btn{width:30px;height:30px;font-size:13px}
}
</style></head><body>

<div class="desktop-ticker"><div class="ticker-lbl"><div class="tk-dot"></div>ANALYZED</div><div class="ticker-railwrap"><div class="ticker-rail" id="ticker-rail"></div></div></div>
<header class="desktop-header">
  <div class="brand"><div class="brand-logo" id="brand-logo-desk">__LOGO_HTML__</div><div class="brand-sep"></div><div><div class="brand-title">DC Intelligence Hub</div><div class="brand-sub">Data Center News · Global &amp; India</div></div></div>
  <nav class="hdr-nav">
    <a class="nav-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action: 'navigate_home', view: 'news'})">📰 News Feed</a>
    <a class="nav-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action: 'navigate_home', view: 'analytics'})">📊 Analytics</a>
    <a class="nav-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action: 'navigate_home', view: 'bookmarks'})">🔖 Saved</a>
  </nav>
  <div class="hdr-right"><div class="live-chip"><div class="live-dot"></div>LIVE</div><div class="hdr-time" id="hdr-clock">—</div></div>
</header>

<div class="desktop-signal"><div class="sig-chip"><div class="sig-icon">📄</div><div><div class="sig-val">__SIG_TOTAL__</div><div class="sig-lbl">Articles</div><div class="sig-delta sig-up">▲ Live</div></div></div><div class="sig-chip"><div class="sig-icon">🇮🇳</div><div><div class="sig-val">__SIG_INDIA__</div><div class="sig-lbl">India Stories</div><div class="sig-delta sig-up">▲ Focus</div></div></div><div class="sig-chip"><div class="sig-icon">⚠</div><div><div class="sig-val">__SIG_HIGH__</div><div class="sig-lbl">High Impact</div><div class="sig-delta sig-warn">! Priority</div></div></div><div class="sig-chip"><div class="sig-icon">🏢</div><div><div class="sig-val">__SIG_ENTITIES__</div><div class="sig-lbl">Entities</div><div class="sig-delta sig-neu">● Tracked</div></div></div><div class="sig-chip"><div class="sig-icon">🌐</div><div><div class="sig-val">__SIG_SOURCES__</div><div class="sig-lbl">Sources</div><div class="sig-delta sig-up">▲ Active</div></div></div><div class="sig-spacer"></div><a href="#" class="sig-analysis-btn current" onclick="event.preventDefault()"><div class="sig-analysis-ico">🏢</div><div class="sig-analysis-txt"><div class="sig-analysis-t">Company Analysis ▾</div><div class="sig-analysis-s">Analyze any company</div></div></a></div>

<header class="mob-header">
  <div class="mob-brand">
    <div class="mob-logo-wrap">__LOGO_HTML__</div>
    <div><div class="mob-brand-name">DC Intelligence Hub</div><div class="mob-brand-sub">Company Analysis</div></div>
  </div>
  <div class="mob-header-right">
    <div class="mob-live-pill"><div class="mob-live-dot"></div>LIVE</div>
    <a class="mob-icon-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action:'navigate_home',view:'news'})" title="News Feed">📰</a>
    <a class="mob-icon-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action:'navigate_home',view:'analytics'})" title="Analytics">📊</a>
    <a class="mob-icon-btn" href="#" onclick="event.preventDefault();sendToStreamlit({action:'navigate_home',view:'bookmarks'})" title="Saved">🔖</a>
  </div>
</header>
<div class="mob-stats">
  <div class="mob-stat"><div class="mob-stat-val">__SIG_TOTAL__</div><div class="mob-stat-lbl">Articles</div></div>
  <div class="mob-stat"><div class="mob-stat-val">__SIG_INDIA__</div><div class="mob-stat-lbl">India</div></div>
  <div class="mob-stat"><div class="mob-stat-val">__SIG_HIGH__</div><div class="mob-stat-lbl">High Impact</div></div>
  <div class="mob-stat"><div class="mob-stat-val">__SIG_ENTITIES__</div><div class="mob-stat-lbl">Entities</div></div>
  <div class="mob-stat"><div class="mob-stat-val">__SIG_SOURCES__</div><div class="mob-stat-lbl">Sources</div></div>
  <div class="mob-stat mob-stat-analysis"><div class="mob-stat-val">🏢</div><div class="mob-stat-lbl">Analysis</div></div>
</div>

<div class="page-wrap">
  <a class="crumb" href="#" onclick="event.preventDefault();sendToStreamlit({action: 'navigate_home', view: 'news'})">← Back to News Feed</a>

  <div class="search-card" id="searchCard">
    <div class="search-grid">
      <div class="field"><label>Company Name <span class="req">*</span></label><input type="text" id="coName" placeholder="e.g., Microsoft Corporation"></div>
      <div class="field"><label>Company Website <span class="req">*</span></label><input type="text" id="coUrl" placeholder="Use www. format, e.g. https://www.microsoft.com"></div>
      <button class="btn-analyze" id="analyzeBtn" onclick="runAnalysis()">✦ Analyze Company</button>
    </div>
    <div class="search-hint">ⓘ Enter the URL in <b>www.</b> format (e.g. https://www.microsoft.com) — this gives the most reliable crawl results. Our AI will crawl the website, extract relevant information and generate comprehensive insights.</div>
    <div class="search-error" id="searchError"></div>
  </div>

  <div class="processing-panel" id="processingPanel">
    <div class="proc-hd">
      <div class="proc-hd-t">Analyzing company website…</div>
      <div class="proc-hd-s" id="procCompanyName">This usually takes 30–90 seconds</div>
    </div>
    <div class="proc-steps" id="procSteps">
      <div class="proc-step" data-step="0">
        <div class="proc-ico">🌐</div>
        <div class="proc-txt"><div class="proc-title">Crawling website</div><div class="proc-sub">Following internal links across the site (BFS, up to 40 pages)</div></div>
        <div class="proc-spin"></div>
      </div>
      <div class="proc-step" data-step="1">
        <div class="proc-ico">📄</div>
        <div class="proc-txt"><div class="proc-title">Extracting &amp; chunking content</div><div class="proc-sub">Cleaning text and splitting into overlapping segments</div></div>
        <div class="proc-spin"></div>
      </div>
      <div class="proc-step" data-step="2">
        <div class="proc-ico">📦</div>
        <div class="proc-txt"><div class="proc-title">Indexing knowledge base</div><div class="proc-sub">Generating embeddings and storing them in ChromaDB</div></div>
        <div class="proc-spin"></div>
      </div>
      <div class="proc-step" data-step="3">
        <div class="proc-ico">🧠</div>
        <div class="proc-txt"><div class="proc-title">Generating AI insights</div><div class="proc-sub">Running a RAG query for each report section</div></div>
        <div class="proc-spin"></div>
      </div>
      <div class="proc-step" data-step="4">
        <div class="proc-ico">💾</div>
        <div class="proc-txt"><div class="proc-title">Saving &amp; finalizing</div><div class="proc-sub">Persisting the report and loading your dashboard</div></div>
        <div class="proc-spin"></div>
      </div>
    </div>
    <div class="proc-error" id="procError"></div>
  </div>

  <div class="tabs-row" id="tabsRow">
    <button class="tab-btn active" data-tab="overview">Overview</button>
    <button class="tab-btn" data-tab="products">Products &amp; Services</button>
    <button class="tab-btn" data-tab="strategy">Strategy</button>
    <button class="tab-btn" data-tab="keyfacts">Key Facts</button>
    <button class="tab-btn" data-tab="news">Recent News</button>
    <button class="tab-btn" data-tab="financial">Financial Signals</button>
    <button class="tab-btn" data-tab="sustainability">Sustainability</button>
  </div>

  <div class="content-grid" id="contentGrid">
    <div id="tabPanels"></div>
    <div>
      <div class="card chat-panel">
        <div class="chat-hd"><div class="chat-hd-l">👤 <b style="font-size:13px">AI Chat Assistant</b></div><span class="chat-badge">RAG Powered</span></div>
        <div class="chat-sub" id="chatSub">Ask anything about the company based on its official website.</div>
        <div class="chat-log" id="chatLog">__CHAT_HTML__</div>
        <div id="quickChips">
          <button class="q-chip" data-q="What does the company do?">What does the company do?</button>
          <button class="q-chip" data-q="What are its key products and services?">What are its key products and services?</button>
          <button class="q-chip" data-q="What is the company's strategy?">What is the company's strategy?</button>
          <button class="q-chip" data-q="What are the latest developments?">What are the latest developments?</button>
        </div>
        <div class="chat-input-row">
          <input type="text" id="chatInput" placeholder="Ask a question about this company...">
          <button class="chat-send" id="chatSendBtn">➤</button>
        </div>
      </div>
      <div class="card"><div class="recent-hd"><span class="card-title" style="margin:0">Recent Analyses</span></div><div id="recentList"></div></div>
    </div>
  </div>
</div>

<!-- Financial insight hover/tap tooltip (screener.in data) -->
<div class="fin-tooltip" id="finTooltip"></div>

<script>
const DB_COMPANIES = __COMPANIES_JSON__;
const ACTIVE_COMPANY = __ACTIVE_COMPANY_JSON__;
const ANALYSIS_ERROR = __ANALYSIS_ERROR_JSON__;
let currentTab = 'overview';
let currentKey = (ACTIVE_COMPANY && DB_COMPANIES[ACTIVE_COMPANY]) ? ACTIVE_COMPANY : null;
const IS_TOUCH = ('ontouchstart' in window) || (navigator.maxTouchPoints > 0);

function esc(s){ return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

// ─── LOGO EXTRACTION ───
// Company logos are fetched client-side from Clearbit's free, keyless
// logo endpoint (https://logo.clearbit.com/{domain}) using the domain
// we already compute in Python. If a company has no logo on file there,
// the <img> onerror hides it and reveals the 🏢 fallback icon sitting
// right behind it, so there's never a broken-image glyph shown.
function logoImgHtml(domain, pxSize){
  pxSize = pxSize || 26;
  const safeDomain = escAttr(domain);
  // Clearbit's free logo API only has entries for a subset of mostly
  // larger/US-centric companies, so smaller or regional domains (like
  // technodigital.in) 404 and used to fall straight through to the 🏢
  // emoji. Google's favicon service indexes almost any domain, so we
  // try that as a second source before giving up to the emoji.
  return `<img src="https://logo.clearbit.com/${safeDomain}?size=128" alt=""
      data-fallback="https://www.google.com/s2/favicons?domain=${safeDomain}&sz=128"
      style="width:100%;height:100%;object-fit:contain;display:block"
      onerror="logoFallback(this)">
    <span style="display:none;width:100%;height:100%;align-items:center;justify-content:center;font-size:${Math.round(pxSize*0.6)}px">🏢</span>`;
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
function escAttr(s){ return esc(s).replace(/"/g,'&quot;'); }

function srcTag(d, field){
  const src = d.factsSources && d.factsSources[field];
  if(src === 'screener'){
    return `<span title="Not stated on the company's own site — sourced from screener.in" style="font-size:8px;font-weight:700;letter-spacing:.04em;color:#2A5C6A;background:#EEF4F5;border:1px solid #AACCD4;border-radius:4px;padding:1px 5px;margin-left:6px;vertical-align:middle;white-space:nowrap">SCREENER</span>`;
  }
  if(src === 'web'){
    return `<span title="Not stated on the company's own site — sourced from a public web search" style="font-size:8px;font-weight:700;letter-spacing:.04em;color:var(--violet);background:var(--violet-bg);border:1px solid var(--violet-bd);border-radius:4px;padding:1px 5px;margin-left:6px;vertical-align:middle;white-space:nowrap">WEB</span>`;
  }
  return '';
}
// ─── FINANCIAL INSIGHT HOVER / TAP TOOLTIP (screener.in) ───
// Shows a compact balance sheet / P&L / cash flow / ratios card when
// hovering (desktop) or tapping (touch/mobile) any of the financial
// stat-cards on the Overview tab. Data comes from d.screenerFinancials,
// populated server-side by
// Services/company_rag_service.py::get_screener_financials() -- only
// present for companies listed on NSE/BSE, so this silently does nothing
// for private/unlisted companies (those cards never get the hover class).
function finMiniTable(section, title){
  if(!section || !section.rows || !section.rows.length) return '';
  const headRow = section.headers && section.headers.length
    ? `<tr><th></th>${section.headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr>` : '';
  const bodyRows = section.rows.slice(0,6).map(r=>
    `<tr><td>${esc(r.label)}</td>${r.values.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`
  ).join('');
  return `<div class="fin-tt-sec-t">${esc(title)}</div><table class="fin-tt-table">${headRow}${bodyRows}</table>`;
}
function financialTooltipHtml(d){
  const fin = d.screenerFinancials;
  if(!fin) return '';
  const ratios = fin.ratios || {};
  const ratioKeys = Object.keys(ratios).slice(0,8);
  const ratioHtml = ratioKeys.length
    ? `<div class="fin-tt-ratios">${ratioKeys.map(k=>`<div class="fin-tt-ratio"><span class="k">${esc(k)}</span><span class="v">${esc(ratios[k])}</span></div>`).join('')}</div>`
    : `<div class="fin-tt-empty">No ratio data available.</div>`;
  const bs = finMiniTable(fin.balance_sheet, '🏦 Balance Sheet');
  const pl = finMiniTable(fin.profit_loss, '📄 Profit &amp; Loss');
  const cf = finMiniTable(fin.cash_flow, '💧 Cash Flow');
  return `<button class="fin-tt-close" onclick="hideFinTooltip()">✕</button><div class="fin-tt-hd"><div class="fin-tt-title">📊 Financial Insight — ${esc(d.name)}</div><span class="fin-tt-src">SCREENER.IN</span></div>
    ${ratioHtml}${bs}${pl}${cf}
    <div class="fin-tt-foot">Figures in ₹ Crores unless noted · Source: screener.in</div>`;
}
function showFinTooltip(evt){
  if(!currentKey) return;
  const d = DB_COMPANIES[currentKey];
  if(!d || !d.screenerFinancials) return;
  const tt = document.getElementById('finTooltip');
  tt.innerHTML = financialTooltipHtml(d);
  moveFinTooltip(evt);
  tt.classList.add('show');
}
function moveFinTooltip(evt){
  const tt = document.getElementById('finTooltip');
  if(!tt.classList.contains('show')) return;
  const vw = window.innerWidth, vh = window.innerHeight;
  if(vw <= 768){
    // On phones the tooltip is pinned full-width by CSS; just anchor it
    // vertically near the tap so it doesn't need per-pixel positioning.
    tt.style.left = '';
    tt.style.top = Math.max(12, Math.min(evt.clientY + 16, vh - 40)) + 'px';
    return;
  }
  const w = tt.offsetWidth || 420, h = tt.offsetHeight || 300;
  let x = evt.clientX + 18, y = evt.clientY + 18;
  if(x + w > vw - 12) x = evt.clientX - w - 18;
  if(y + h > vh - 12) y = Math.max(12, vh - h - 12);
  tt.style.left = x + 'px';
  tt.style.top = y + 'px';
}
function hideFinTooltip(){
  document.getElementById('finTooltip').classList.remove('show');
}
function toggleFinTooltip(evt){
  const tt = document.getElementById('finTooltip');
  const point = evt.touches && evt.touches[0] ? evt.touches[0] : evt;
  if(tt.classList.contains('show')){ hideFinTooltip(); return; }
  showFinTooltip(point);
}
document.addEventListener('click', function(e){
  const tt = document.getElementById('finTooltip');
  if(!tt.classList.contains('show')) return;
  if(tt.contains(e.target) || e.target.closest('.fin-hoverable')) return;
  hideFinTooltip();
});

function tabOverview(d){
  const hl = d.highlights.length ? d.highlights.map(h=>`<div class="highlight-item"><span class="hl-check">✓</span>${esc(h)}</div>`).join('') : `<div class="empty-desc">No highlights yet.</div>`;
  const s = d.stats;
  const hasFin = !!(d.screenerFinancials && Object.keys(d.screenerFinancials).length);
  const finCls = hasFin ? 'fin-hoverable has-data' : '';
  const finAttrs = hasFin
    ? (IS_TOUCH
        ? `onclick="event.stopPropagation();toggleFinTooltip(event)"`
        : `onmouseenter="showFinTooltip(event)" onmouseleave="hideFinTooltip()" onmousemove="moveFinTooltip(event)"`)
    : '';
  return `<div class="card"><div class="overview-top"><div class="co-desc"><div class="card-title">Company Overview</div><div class="md-container">${d.description}</div><div class="info-grid"><div class="info-item"><div class="info-ico">🏭</div><div><div class="info-lbl">Industry</div><div class="info-val">${esc(d.industry)}</div></div></div><div class="info-item"><div class="info-ico">📅</div><div><div class="info-lbl">Founded</div><div class="info-val">${esc(d.founded)}${srcTag(d,'founded_year')}</div></div></div><div class="info-item"><div class="info-ico">📍</div><div><div class="info-lbl">Headquarters</div><div class="info-val">${esc(d.hq)}${srcTag(d,'headquarters')}</div></div></div><div class="info-item"><div class="info-ico">👥</div><div><div class="info-lbl">Employees</div><div class="info-val">${esc(d.employees)}${srcTag(d,'employee_count')}</div></div></div></div></div><div><div class="co-brand"><div class="co-logo-box">${logoImgHtml(d.domain,30)}</div><span class="co-brand-name">${esc(d.name)}</span></div><a class="co-link" href="https://${esc(d.domain)}" target="_blank" rel="noopener">${esc(d.domain)} ↗</a><div style="margin-top:18px"><div class="card-title" style="margin-bottom:8px">Key Highlights</div>${hl}</div></div></div><div class="stat-cards-row"><div class="stat-card ${finCls}" ${finAttrs}><div class="stat-ico">💰</div><div class="stat-lbl">Revenue</div><div class="stat-val">${esc(s.revenue)}${srcTag(d,'revenue')}</div></div><div class="stat-card ${finCls}" ${finAttrs}><div class="stat-ico">📈</div><div class="stat-lbl">Operating Income</div><div class="stat-val">${esc(s.opIncome)}${srcTag(d,'operating_income')}</div></div><div class="stat-card ${finCls}" ${finAttrs}><div class="stat-ico">💵</div><div class="stat-lbl">Net Income</div><div class="stat-val">${esc(s.netIncome)}${srcTag(d,'net_income')}</div></div><div class="stat-card ${finCls}" ${finAttrs}><div class="stat-ico">📊</div><div class="stat-lbl">Market Cap</div><div class="stat-val">${esc(s.marketCap)}${srcTag(d,'market_cap')}</div></div><div class="stat-card"><div class="stat-ico">🌐</div><div class="stat-lbl">Global Presence</div><div class="stat-val">${esc(s.presence)}${srcTag(d,'global_presence')}</div></div></div></div><div class="card"><div class="card-title">How it works</div><div class="how-steps"><div class="step"><div class="step-ico">🌐</div><div><div class="step-num">1</div><div class="step-title">Crawl Website</div><div class="step-desc">We crawl the company website and extract relevant pages.</div></div><div class="step-arrow">→</div></div><div class="step"><div class="step-ico">📄</div><div><div class="step-num">2</div><div class="step-title">Extract &amp; Process</div><div class="step-desc">Content is cleaned, chunked and processed for analysis.</div></div><div class="step-arrow">→</div></div><div class="step"><div class="step-ico">📦</div><div><div class="step-num">3</div><div class="step-title">RAG Analysis</div><div class="step-desc">Our AI analyzes the data and generates insights using RAG.</div></div><div class="step-arrow">→</div></div><div class="step"><div class="step-ico">💡</div><div><div class="step-num">4</div><div class="step-title">Get Insights</div><div class="step-desc">View comprehensive insights and ask questions via AI chat.</div></div></div></div></div>`;
}
function tabGeneric(title, content, ico){
  if(!content) return `<div class="card"><div class="empty-state"><div class="empty-ico">${ico}</div><div class="empty-title">No ${title.toLowerCase()} data yet</div><div class="empty-desc">Run Analyze to fetch insights.</div></div></div>`;
  return `<div class="card"><div class="card-title">${title}</div><div class="md-container">${content}</div></div>`;
}

const TAB_RENDERERS = {
  overview: tabOverview,
  products: (d) => tabGeneric('Products & Services', d.products_text, '📦'),
  strategy: (d) => tabGeneric('Strategic Focus', d.strategy_text, '🧭'),
  keyfacts: (d) => tabGeneric('Key Facts', d.keyFacts_text, '🗂️'),
  news: (d) => tabGeneric('Recent News', d.news_text, '📰'),
  financial: (d) => tabGeneric('Financial Signals', d.financial_text, '📊'),
  sustainability: (d) => tabGeneric('Sustainability', d.sustainability_text, '🌱')
};

function renderTab(tabId){
  currentTab = tabId;
  document.querySelectorAll('.tab-btn').forEach(b=>b.classList.toggle('active', b.dataset.tab===tabId));
  const activeBtn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
  if(activeBtn && activeBtn.scrollIntoView) activeBtn.scrollIntoView({block:'nearest', inline:'center'});
  const panels = document.getElementById('tabPanels');
  if(!currentKey){ panels.innerHTML = `<div class="card"><div class="empty-state"><div class="empty-ico">🏢</div><div class="empty-title">No company loaded</div><div class="empty-desc">Enter a company name and website above, then click Analyze.</div></div></div>`; return; }
  const d = DB_COMPANIES[currentKey];
  if(d) panels.innerHTML = TAB_RENDERERS[tabId](d);
}

function loadCompany(key){
  currentKey = key;
  const d = DB_COMPANIES[key];
  if(!d) return;
  document.getElementById('coName').value = d.name;
  document.getElementById('coUrl').value = 'https://' + d.domain;
  document.getElementById('chatSub').textContent = `Ask anything about ${d.name} based on its official website.`;
  renderRecentList();
  renderTab(currentTab);
}

function renderRecentList(){
  const wrap = document.getElementById('recentList');
  const keys = Object.keys(DB_COMPANIES);
  if(!keys.length){ wrap.innerHTML = `<div class="empty-desc">No analyses yet.</div>`; return; }
  wrap.innerHTML = keys.map(key=>{
    const c = DB_COMPANIES[key];
    const active = key===currentKey ? 'active' : '';
    return `<div class="recent-item ${active}" data-key="${escAttr(key)}"><div class="recent-ico">${logoImgHtml(c.domain,18)}</div><div><div class="recent-name">${esc(c.name)}</div><div class="recent-url">${esc(c.domain)}</div></div><div class="recent-time">click to load</div></div>`;
  }).join('');
  wrap.querySelectorAll('.recent-item').forEach(el=>{ el.addEventListener('click', ()=> loadCompany(el.dataset.key)); });
}

// ─── TICKER — populated from Recent Analyses, same visual pattern as the News Feed ticker ───
function renderTicker(){
  const rail = document.getElementById('ticker-rail');
  if(!rail) return;
  const keys = Object.keys(DB_COMPANIES);
  if(!keys.length){
    rail.innerHTML = `<div class="ti"><span>No companies analyzed yet — run your first Analyze above</span></div>`;
    return;
  }
  let h = '';
  keys.forEach(key=>{
    const c = DB_COMPANIES[key];
    h += `<div class="ti" onclick="loadCompany('${escAttr(key)}');switchToTab('overview')"><b>${esc(c.name)}</b><span class="ti-badge ti-L">${esc(c.industry)}</span><span>${esc(c.domain)}</span></div>`;
  });
  rail.innerHTML = h + h;
}
function switchToTab(id){ renderTab(id); window.scrollTo({top:0,behavior:'smooth'}); }

document.querySelectorAll('.tab-btn').forEach(btn=>{ btn.addEventListener('click', ()=> renderTab(btn.dataset.tab)); });

// ==========================================
// BRIDGE: send an action back to Python.
// The iframe (from st.iframe) is sandboxed WITHOUT
// allow-top-navigation, so top.location.href navigation is silently
// blocked. The sandbox DOES include allow-same-origin, so we reach
// window.parent.document directly and drive a hidden native
// st.text_input() there via its native property setter (bypassing
// React's controlled-value guard), then fire the events Streamlit's
// frontend listens for. That registers as a normal widget change and
// triggers a normal rerun — no navigation required.
// ==========================================
function sendToStreamlit(data){
  try{
    const pdoc = window.parent.document;
    const input = pdoc.querySelector('input[placeholder="__CA_BRIDGE__"]');
    if(!input){
      console.error('DC Intelligence bridge: hidden input not found in parent document');
      return;
    }
    const nativeSetter = Object.getOwnPropertyDescriptor(window.parent.HTMLInputElement.prototype, 'value').set;
    nativeSetter.call(input, JSON.stringify(data));
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new KeyboardEvent('keydown', { bubbles: true, key: 'Enter', code: 'Enter', keyCode: 13, which: 13 }));
    input.blur();
  }catch(e){
    console.error('DC Intelligence bridge error', e);
  }
}

// ─── PROCESSING STEPS PANEL ───
// Streamlit re-runs synchronously: once index_company_website() ->
// generate_company_analysis() -> save_company_analysis() finish in
// Python, the ENTIRE iframe gets replaced with the finished report.
// So this stepper doesn't get live per-stage signals from Python — it
// estimates progress on a timer, timed roughly to how long each real
// stage takes. Once Python finishes, this whole DOM (and its timers)
// gets thrown away and replaced by the real rendered result, so it
// never gets "stuck" showing a stale step.
const PROC_DURATIONS = [9000, 6000, 7000, 22000, 4000];
let procTimer = null;

function stepThrough(stepIdx){
  const steps = document.querySelectorAll('#procSteps .proc-step');
  steps.forEach((el,i)=>{
    el.classList.toggle('done', i<stepIdx);
    el.classList.toggle('active', i===stepIdx);
  });
  if(stepIdx >= steps.length-1){
    // Fake timer has run out but Python hasn't rerun yet — this is NORMAL
    // for companies that trigger the missing-facts web/screener fallback
    // (several sequential Groq + search calls). Say so explicitly instead
    // of silently spinning forever with no explanation.
    const sub = document.getElementById('procCompanyName');
    if(sub) sub.textContent = 'Still working — this company needs extra lookups (financial data, missing facts). This can take a few minutes for some companies.';
    return;
  }
  procTimer = setTimeout(()=>stepThrough(stepIdx+1), PROC_DURATIONS[stepIdx]);
}

function showProcessingPanel(name){
  document.getElementById('searchCard').style.display = 'none';
  document.getElementById('tabsRow').style.display = 'none';
  document.getElementById('contentGrid').style.display = 'none';
  document.getElementById('processingPanel').style.display = 'block';
  document.getElementById('procCompanyName').textContent = `Analyzing ${name} · this usually takes 30–90 seconds`;
  document.getElementById('procError').classList.remove('show');
  clearTimeout(procTimer);
  stepThrough(0);
  document.getElementById('processingPanel').scrollIntoView({block:'start', behavior:'smooth'});
}

function runAnalysis(){
  const name = document.getElementById('coName').value.trim();
  const url = document.getElementById('coUrl').value.trim();
  const errEl = document.getElementById('searchError');
  errEl.classList.remove('show');

  if(!name || !url){
    errEl.textContent = 'Please enter both a company name and website.';
    errEl.classList.add('show'); return;
  }

  showProcessingPanel(name);
  sendToStreamlit({action: "analyze", name: name, url: url});
}

// If Python captured an error on the PREVIOUS analyze attempt, this
// rerun lands here with ANALYSIS_ERROR set. Show it inside the
// processing panel instead of silently reverting to the search form,
// so the failure is visible rather than looking like nothing happened.
if(ANALYSIS_ERROR){
  document.getElementById('searchCard').style.display = 'none';
  document.getElementById('tabsRow').style.display = currentKey ? '' : 'none';
  document.getElementById('contentGrid').style.display = currentKey ? '' : 'none';
  document.getElementById('processingPanel').style.display = 'block';
  document.getElementById('procCompanyName').textContent = 'Analysis failed';
  document.querySelectorAll('#procSteps .proc-step').forEach(el=>el.classList.remove('active','done'));
  const errBox = document.getElementById('procError');
  errBox.textContent = ANALYSIS_ERROR;
  errBox.classList.add('show');
}

function sendChat(question){
  question = (question||'').trim();
  if(!question || !currentKey) return;

  document.getElementById('chatInput').disabled = true;
  document.getElementById('chatSendBtn').disabled = true;

  const log = document.getElementById('chatLog');
  log.style.display = 'flex';
  log.innerHTML += `<div class='msg user'>${esc(question)}</div><div class='msg assistant' style='color:var(--t3);font-style:italic'>Thinking…</div>`;
  log.scrollTop = log.scrollHeight;

  sendToStreamlit({action: "chat", q: question, co: currentKey});
}

document.getElementById('chatSendBtn').addEventListener('click', ()=> sendChat(document.getElementById('chatInput').value));
document.getElementById('chatInput').addEventListener('keydown', e=>{ if(e.key==='Enter') sendChat(e.target.value); });
document.getElementById('quickChips').addEventListener('click', e=>{
  const btn = e.target.closest('.q-chip');
  if(btn && !btn.disabled) sendChat(btn.dataset.q);
});

function tick(){
  const n=new Date();
  const d=n.toLocaleDateString('en-IN',{day:'2-digit',month:'short',year:'numeric'}).toUpperCase();
  const t=n.toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
  const el=document.getElementById('hdr-clock');if(el)el.innerHTML=d+'<br>'+t+' IST';
}
tick();setInterval(tick,1000);

// ── INITIAL PAINT ──
if(currentKey){
  const d = DB_COMPANIES[currentKey];
  document.getElementById('coName').value = d.name;
  document.getElementById('coUrl').value = 'https://' + d.domain;
  document.getElementById('chatSub').textContent = `Ask anything about ${d.name} based on its official website.`;
}
renderRecentList();
renderTicker();
renderTab(currentTab);
const _chatLogEl = document.getElementById('chatLog');
if(_chatLogEl && _chatLogEl.innerHTML.trim() !== ''){
  _chatLogEl.style.display = 'flex';
  _chatLogEl.scrollTop = _chatLogEl.scrollHeight;
}

// ─── HEIGHT SYNC (safety net on top of st.iframe's height="content") ───
// This page's height swings a lot (search form -> processing panel ->
// full report -> tab switches -> chat log growing -> logo images
// loading async), and those changes happen after st.iframe's own first
// measurement. Keep re-reporting the real height so the iframe never
// falls short and shows its own scrollbar.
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
document.querySelectorAll('img').forEach(img=>{
  if(!img.complete) img.addEventListener('load', reportHeightToStreamlit, {once:true});
});
setInterval(reportHeightToStreamlit, 800);
reportHeightToStreamlit();
</script></body></html>
"""

logo_html = (f'<img src="data:image/png;base64,{LOGO_B64}" alt="Techno Digital">'
             if LOGO_B64 else '<span class="fallback">TD</span>')

DASHBOARD_HTML = DASHBOARD_HTML.replace("__COMPANIES_JSON__", _safe_json(companies_js_dict))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__ACTIVE_COMPANY_JSON__", _safe_json(active_company))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__ANALYSIS_ERROR_JSON__", _safe_json(analysis_error))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__CHAT_HTML__", chat_html)
DASHBOARD_HTML = DASHBOARD_HTML.replace("__LOGO_HTML__", logo_html)
DASHBOARD_HTML = DASHBOARD_HTML.replace("__SIG_TOTAL__", str(signal_stats["total"]))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__SIG_INDIA__", str(signal_stats["india"]))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__SIG_HIGH__", str(signal_stats["high_impact"]))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__SIG_ENTITIES__", str(signal_stats["entities"]))
DASHBOARD_HTML = DASHBOARD_HTML.replace("__SIG_SOURCES__", str(signal_stats["sources"]))

# Hidden native Streamlit widget that acts as the JS -> Python bridge.
# Must be rendered on every run (Streamlit needs to watch it for
# changes) and stays invisible via the CSS rule added above.
st.text_input(
    "Bridge",
    key="ca_bridge",
    placeholder="__CA_BRIDGE__",
    label_visibility="collapsed",
)

components.html(DASHBOARD_HTML, height=900, scrolling=True)
