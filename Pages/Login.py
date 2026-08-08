import os
import sys
import base64

import streamlit as st

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from Services.auth_service import verify_login, register_user, start_session, is_authenticated

st.set_page_config(
    page_title="Sign In · DC Intelligence Hub",
    page_icon="🔐",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# ──────────────────────────────────────────────────────────
# Already logged in? Skip straight to the dashboard.
# ──────────────────────────────────────────────────────────
if is_authenticated():
    st.success("You are already logged in!")
    # Put your main dashboard code or content here, or simply stop rendering the login form
    st.stop()


# ──────────────────────────────────────────────────────────
# LOGO (unchanged from original)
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
LOGO_HTML = (
    f'<img src="data:image/png;base64,{LOGO_B64}" alt="Techno Digital">'
    if LOGO_B64 else '<span class="tdi-fallback">TD</span>'
)

# ──────────────────────────────────────────────────────────
# STYLE — exact match to the DC Intelligence Hub mockup on desktop,
# with a fully reworked mobile layout below 640px: the header
# stacks into two clean rows, the hero and form get real mobile
# spacing/touch targets, and the feature strip becomes a vertical
# stack instead of an awkward wrap.
# ──────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Sora:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
  --navy:#0e1a30; --navy-2:#101d36;
  --cream:#f4f1ea; --amber:#f2a91b; --amber-dark:#e0980f;
  --text-dark:#1c2536; --text-muted:#6b7280;
  --border:#e5e1d8; --field-bg:#eeece5;
  --red:#8B2A1A; --red-bg:#FBF1EE; --red-bd:#DFBDB4;
  --sage:#2E5C45; --sage-bg:#EDF4F0; --sage-bd:#A8CABB;
}

#MainMenu, header, footer {visibility:hidden;}
[data-testid="stHeader"] {display:none;}
[data-testid="stAppViewContainer"] {background:var(--cream);}
body, .stApp {font-family:-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color:var(--text-dark);}

/* Make the page container itself truly edge-to-edge (no max-width,
   no side padding) so the header can just be width:100% — no
   "break out of the container" trick needed, and nothing for any
   ancestor's overflow-x:hidden to clip. Content sections below the
   header get their own max-width + side padding individually. */
.block-container{
  max-width:100% !important; width:100% !important;
  padding-left:0 !important; padding-right:0 !important;
  padding-top:1rem !important; margin:0 !important;
}

.tdi-content-pad{
  width:calc(100% - 40px); max-width:700px; margin:0 auto; box-sizing:border-box;
}

/* ══════════════ HEADER ══════════════ */
.tdi-header-marker, .tdi-header-actions-marker, .tdi-btn-ghost-marker, .tdi-btn-pill-marker{display:none;}

div[data-testid="stHorizontalBlock"]:has(.tdi-header-marker){
  position:relative; left:50%; right:50%; margin-left:-50vw; margin-right:-50vw; width:100vw;
  background:var(--navy); border-bottom:3px solid var(--amber);
  margin-top:-1rem; margin-bottom:70px;
  padding:18px 40px !important; align-items:center !important;
}
.tdi-brand{display:flex; align-items:center; gap:12px;}
.tdi-brand img{height:120px; width:auto; display:block;}
.tdi-fallback{
  width:34px; height:34px; border-radius:8px;
  background:linear-gradient(135deg,var(--amber),var(--amber-dark));
  display:flex; align-items:center; justify-content:center;
  font-family:'Sora',sans-serif; font-size:14px; font-weight:800; color:var(--navy);
}
.tdi-header-title{text-align:center;}
.tdi-header-title .h-name{font-family:'Sora',sans-serif; font-size:22px; font-weight:800; color:#fff; letter-spacing:0.2px; margin:0;}
.tdi-header-title .h-sub{font-size:11px; color:#9aa3b5; margin-top:2px; letter-spacing:2px; font-weight:600;}

/* header action buttons */
div[data-testid="column"]:has(.tdi-header-actions-marker){
  display:flex; align-items:center; justify-content:flex-end;
}
div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stHorizontalBlock"]{
  max-width:none !important; width:auto !important; margin:0 !important;
  gap:24px !important; align-items:center !important; justify-content:flex-end !important;
  flex-wrap:nowrap !important;
}
div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{
  width:auto !important; flex:0 0 auto !important; min-width:0 !important;
}
div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stButton"]{ width:auto !important; }
div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stButton"] button{
  width:auto !important; white-space:nowrap; height:40px !important;
  display:flex !important; align-items:center !important; justify-content:center !important;
}

.element-container:has(.tdi-btn-ghost-marker) + div .element-container div[data-testid="stButton"] button,
.element-container:has(.tdi-btn-ghost-marker) + .element-container div[data-testid="stButton"] button{
  background:transparent !important; border:none !important; color:#fff !important;
  font-weight:600 !important; font-size:18px !important; padding:12px 10px !important; box-shadow:none !important;
}
.element-container:has(.tdi-btn-ghost-marker) + div .element-container div[data-testid="stButton"] button p,
.element-container:has(.tdi-btn-ghost-marker) + .element-container div[data-testid="stButton"] button p{
  color:#fff !important; font-weight:700 !important; font-size:18px !important;
}
.element-container:has(.tdi-btn-ghost-marker) + div .element-container div[data-testid="stButton"] button:hover p,
.element-container:has(.tdi-btn-ghost-marker) + .element-container div[data-testid="stButton"] button:hover p{
  color:var(--amber) !important;
}

.element-container:has(.tdi-btn-pill-marker) + div .element-container div[data-testid="stButton"] button,
.element-container:has(.tdi-btn-pill-marker) + .element-container div[data-testid="stButton"] button{
  background:#fff !important; border:none !important; color:var(--navy) !important;
  font-weight:700 !important; font-size:14px !important; border-radius:8px !important; padding:10px 18px !important;
}
.element-container:has(.tdi-btn-pill-marker) + div .element-container div[data-testid="stButton"] button p,
.element-container:has(.tdi-btn-pill-marker) + .element-container div[data-testid="stButton"] button p{
  color:var(--navy) !important; font-weight:700 !important; font-size:14px !important;
}
.element-container:has(.tdi-btn-pill-marker) + div .element-container div[data-testid="stButton"] button:hover,
.element-container:has(.tdi-btn-pill-marker) + .element-container div[data-testid="stButton"] button:hover{
  filter:brightness(0.97);
}

/* ══════════════ HERO ══════════════ */
.tdi-icon-circle{
  width:100px; height:100px; border-radius:50%; background:#fdf1da;
  display:flex; align-items:center; justify-content:center; margin:0 auto 28px;
}
.tdi-lock-badge{
  width:60px; height:60px; border-radius:14px;
  background:linear-gradient(135deg,var(--amber),var(--amber-dark));
  display:flex; align-items:center; justify-content:center;
}
.tdi-card-hd{text-align:center; padding:0 20px;}
.tdi-title{font-size:40px; font-weight:800; margin:0 0 14px; color:var(--text-dark);}
.tdi-sub-row{display:flex; align-items:center; justify-content:center; gap:16px; margin-bottom:50px;}
.tdi-sub-row .line{width:40px; height:1px; background:var(--amber); position:relative; flex-shrink:0;}
.tdi-sub-row .line::after{
  content:''; position:absolute; right:-4px; top:-3px; width:0; height:0;
  border-top:3px solid transparent; border-bottom:3px solid transparent; border-left:5px solid var(--amber);
}
.tdi-sub-row .line.left::after{
  right:auto; left:-4px; border-left:none; border-right:5px solid var(--amber);
}
.tdi-sub{margin:0; color:var(--text-muted); font-size:16px;}

/* ══════════════ FORM CARD ══════════════ */
div[data-testid="stForm"]{
  background:#fff; max-width:590px; margin:0 auto; padding:40px !important;
  border-radius:16px; box-shadow:0 20px 50px rgba(20,25,40,0.06); border:1px solid var(--border);
}

div[data-testid="stTextInput"] label p{
  font-weight:700 !important; font-size:14px !important; color:var(--text-dark) !important; margin-bottom:10px !important;
}
div[data-testid="stTextInput"] input{
  background:var(--field-bg) !important; border:1px solid var(--border) !important;
  border-radius:10px !important; padding:15px 16px 15px 46px !important; font-size:15px !important;
  color:var(--text-dark) !important; transition:all .18s;
}
div[data-testid="stTextInput"] input:focus{
  border-color:var(--amber) !important; background:#fff !important; box-shadow:none !important;
}
div[data-testid="stTextInput"] input::placeholder{ color:#9aa0ab !important; }

/* icon-in-field: username (person) then password (lock) */
div[data-testid="stForm"] div[data-testid="stTextInput"]:nth-of-type(1) div:has(> input){position:relative;}
div[data-testid="stForm"] div[data-testid="stTextInput"]:nth-of-type(1) div:has(> input)::before{
  content:"";position:absolute;left:15px;top:50%;transform:translateY(-50%);
  width:18px;height:18px;pointer-events:none;z-index:2;
  background-repeat:no-repeat;background-size:contain;
  background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%237a8291' stroke-width='2'><circle cx='12' cy='8' r='4'/><path d='M4 20c0-4 4-6 8-6s8 2 8 6'/></svg>");
}
div[data-testid="stForm"] div[data-testid="stTextInput"]:nth-of-type(2) div:has(> input){position:relative;}
div[data-testid="stForm"] div[data-testid="stTextInput"]:nth-of-type(2) div:has(> input)::before{
  content:"";position:absolute;left:15px;top:50%;transform:translateY(-50%);
  width:18px;height:18px;pointer-events:none;z-index:2;
  background-repeat:no-repeat;background-size:contain;
  background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%237a8291' stroke-width='2'><rect x='5' y='11' width='14' height='9' rx='2'/><path d='M8 11V7a4 4 0 0 1 8 0v4'/></svg>");
}

/* remember me + forgot password row */
div[data-testid="stCheckbox"] label p{
  font-size:14px !important; font-weight:600 !important; color:var(--text-dark) !important;
}
.tdi-forgot{
  display:flex; align-items:center; justify-content:flex-end; height:100%;
  font-size:14px; font-weight:600;
}
.tdi-forgot a{color:#3f5273; text-decoration:none;}

/* amber "Sign In →" submit button, full width */
div[data-testid="stForm"] .element-container:has(div[data-testid="stFormSubmitButton"]){ width:100% !important; }
div[data-testid="stFormSubmitButton"]{ width:100% !important; display:block !important; margin-top:10px; }
div[data-testid="stFormSubmitButton"] > button,
div[data-testid="stFormSubmitButton"] button{
  width:100% !important; min-width:100% !important; display:flex !important;
  align-items:center !important; justify-content:center !important;
  background:linear-gradient(135deg,var(--amber),var(--amber-dark)) !important; color:var(--navy) !important;
  border:none !important; font-size:17px !important; font-weight:800 !important;
  padding:16px 0 !important; border-radius:10px !important; transition:all .18s;
}
div[data-testid="stFormSubmitButton"] button:hover{ filter:brightness(1.03); }
div[data-testid="stFormSubmitButton"] button p{ color:var(--navy) !important; font-weight:800 !important; font-size:17px !important; }

/* ══════════════ FEATURE STRIP ══════════════ */
.tdi-features{
  display:flex; justify-content:center; gap:60px; margin-top:55px; flex-wrap:wrap;
}
.tdi-feature{display:flex; align-items:center; gap:14px;}
.tdi-feature .f-icon{
  width:44px; height:44px; border-radius:50%; background:#fdf1da;
  display:flex; align-items:center; justify-content:center; flex-shrink:0;
}
.tdi-feature .f-title{font-weight:700; font-size:15px; color:var(--text-dark);}
.tdi-feature .f-sub{font-size:13px; color:var(--text-muted);}

/* ══════════════ FOOTER ══════════════ */
.tdi-foot{
  text-align:center; padding:24px 0 8px; border-top:1px solid var(--border); margin-top:40px;
  font-size:12px; letter-spacing:2px; color:#a9afb9; font-family:'Courier New',monospace;
}

div[data-testid="stAlertContentError"]{
  background:var(--red-bg) !important; border:1px solid var(--red-bd) !important;
  color:var(--red) !important; border-radius:8px !important; font-size:12px !important;
}
div[data-testid="stAlertContentSuccess"]{
  background:var(--sage-bg) !important; border:1px solid var(--sage-bd) !important;
  color:var(--sage) !important; border-radius:8px !important; font-size:12px !important;
}

/* ═══════════════════════════════════════════════════════════════
   MOBILE — real app-like layout, not just shrunken desktop.
   Header becomes two clean rows (brand+title / actions), hero and
   form get edge-to-edge cards with proper touch targets (44px+),
   and the feature strip stacks into full-width rows.
   ═══════════════════════════════════════════════════════════════ */
@media (max-width: 640px) {

  .block-container{ padding-top:0 !important; }

  /* ---- Header: wrap into brand row + actions row ---- */
  div[data-testid="stHorizontalBlock"]:has(.tdi-header-marker){
    flex-wrap:wrap !important; row-gap:14px !important;
    padding:16px 18px 14px !important; margin-bottom:36px;
  }
  /* logo+title column takes full width, first row */
  div[data-testid="stHorizontalBlock"]:has(.tdi-header-marker) > div[data-testid="column"]:nth-child(1),
  div[data-testid="stHorizontalBlock"]:has(.tdi-header-marker) > div[data-testid="column"]:nth-child(2){
    flex:1 1 auto !important; width:auto !important; min-width:0 !important;
  }
  /* actions column: full width, second row, buttons centered */
  div[data-testid="stHorizontalBlock"]:has(.tdi-header-marker) > div[data-testid="column"]:nth-child(3){
    flex:1 1 100% !important; width:100% !important; order:3;
  }
  div[data-testid="column"]:has(.tdi-header-actions-marker){
    justify-content:center !important;
  }
  div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stHorizontalBlock"]{
    width:100% !important; gap:12px !important;
  }
  div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{
    flex:1 1 50% !important; width:50% !important;
  }
  div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stButton"]{ width:100% !important; }
  div[data-testid="column"]:has(.tdi-header-actions-marker) div[data-testid="stButton"] button{
    width:100% !important; height:44px !important;
  }
  .element-container:has(.tdi-btn-ghost-marker) + div .element-container div[data-testid="stButton"] button,
  .element-container:has(.tdi-btn-ghost-marker) + .element-container div[data-testid="stButton"] button{
    background:rgba(255,255,255,0.08) !important; border-radius:8px !important;
    font-size:14px !important; padding:10px !important;
  }
  .element-container:has(.tdi-btn-ghost-marker) + div .element-container div[data-testid="stButton"] button p,
  .element-container:has(.tdi-btn-ghost-marker) + .element-container div[data-testid="stButton"] button p{
    font-size:14px !important;
  }
  .element-container:has(.tdi-btn-pill-marker) + div .element-container div[data-testid="stButton"] button,
  .element-container:has(.tdi-btn-pill-marker) + .element-container div[data-testid="stButton"] button{
    font-size:14px !important; padding:10px !important;
  }

  .tdi-brand img{ height:38px; }
  .tdi-fallback{ width:30px; height:30px; font-size:12px; }
  .tdi-header-title{ text-align:left; }
  .tdi-header-title .h-name{ font-size:16px; }
  .tdi-header-title .h-sub{ font-size:8px; letter-spacing:1.4px; }

  /* ---- Hero ---- */
  .tdi-icon-circle{ width:72px; height:72px; margin:0 auto 18px; }
  .tdi-lock-badge{ width:42px; height:42px; border-radius:10px; }
  .tdi-lock-badge svg{ width:20px; height:20px; }
  .tdi-card-hd{ padding:0 16px; }
  .tdi-title{ font-size:24px; margin:0 0 10px; }
  .tdi-sub-row{ margin-bottom:28px; gap:10px; }
  .tdi-sub-row .line{ width:24px; }
  .tdi-sub{ font-size:13px; line-height:1.4; }

  /* ---- Form card: edge-to-edge, app-style ---- */
  .tdi-content-pad{ width:100%; padding:0 16px; }
  div[data-testid="stForm"]{
    padding:22px 18px !important; border-radius:14px;
    box-shadow:0 8px 24px rgba(20,25,40,0.08);
  }
  div[data-testid="stTextInput"] label p{ font-size:13px !important; margin-bottom:6px !important; }
  div[data-testid="stTextInput"] input{
    padding:14px 14px 14px 42px !important; font-size:16px !important; /* 16px avoids iOS auto-zoom */
  }

  /* remember me / forgot password: stack vertically, full width */
  div[data-testid="stForm"] div[data-testid="stHorizontalBlock"]{
    flex-wrap:wrap !important; row-gap:10px !important;
  }
  div[data-testid="stForm"] div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{
    flex:1 1 100% !important; width:100% !important;
  }
  .tdi-forgot{ justify-content:flex-start !important; }

  div[data-testid="stFormSubmitButton"] button{
    padding:15px 0 !important; font-size:16px !important; min-height:48px;
  }

  /* ---- Feature strip: vertical stack, full width rows ---- */
  .tdi-features{
    flex-direction:column; align-items:stretch; gap:16px;
    margin-top:32px; padding:0 16px;
  }
  .tdi-feature{
    background:#fff; border:1px solid var(--border); border-radius:12px;
    padding:14px 16px; gap:12px;
  }
  .tdi-feature .f-icon{ width:38px; height:38px; }
  .tdi-feature .f-title{ font-size:14px; }
  .tdi-feature .f-sub{ font-size:12px; }

  /* ---- Footer ---- */
  .tdi-foot{ font-size:10px; letter-spacing:1.5px; padding:18px 16px 8px; }
}

/* Extra-small phones (< 380px) */
@media (max-width: 380px) {
  .tdi-title{ font-size:21px; }
  .tdi-sub-row .line{ display:none; }
  div[data-testid="stForm"]{ padding:18px 14px !important; }
}
</style>
""", unsafe_allow_html=True)


# ──────────────────────────────────────────────────────────
# HEADER ROW — logo (left) · title (center) · Sign In / Create
# Account nav actions (right), all inside one navy bar.
# ──────────────────────────────────────────────────────────
if "auth_mode" not in st.session_state:
    st.session_state["auth_mode"] = "signin"

hcol1, hcol2, hcol3 = st.columns([1.1, 1.6, 1.3])

with hcol1:
    st.markdown(f"""
    <div class="tdi-header-marker"></div>
    <div class="tdi-brand">{LOGO_HTML}</div>
    """, unsafe_allow_html=True)

with hcol2:
    st.markdown("""
    <div class="tdi-header-title">
      <div class="h-name">DC Intelligence Hub</div>
      <div class="h-sub">DATA CENTER NEWS · GLOBAL &amp; INDIA</div>
    </div>
    """, unsafe_allow_html=True)

with hcol3:
    st.markdown('<div class="tdi-header-actions-marker"></div>', unsafe_allow_html=True)
    acol1, acol2 = st.columns([1, 1.3], gap="small")
    with acol1:
        st.markdown('<span class="tdi-btn-ghost-marker"></span>', unsafe_allow_html=True)
        if st.button("Sign In", key="btn_mode_signin"):
            st.session_state["auth_mode"] = "signin"
            st.rerun()
    with acol2:
        st.markdown('<span class="tdi-btn-pill-marker"></span>', unsafe_allow_html=True)
        if st.button("Create Account", key="btn_mode_signup"):
            st.session_state["auth_mode"] = "signup"
            st.rerun()

mode = st.session_state["auth_mode"]

LOCK_SVG = """<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#0e1a30" stroke-width="2"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>"""
SPARKLE_SVG = """<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#0e1a30" stroke-width="2"><path d="M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2 2-5z"/></svg>"""

if mode == "signin":
    st.markdown(f"""
    <div class="tdi-icon-circle"><div class="tdi-lock-badge">{LOCK_SVG}</div></div>
    <div class="tdi-card-hd">
      <div class="tdi-title">Welcome back</div>
      <div class="tdi-sub-row">
        <span class="line left"></span>
        <span class="tdi-sub">Sign in with your own account to continue</span>
        <span class="line"></span>
      </div>
    </div>
    """, unsafe_allow_html=True)

    with st.form("login_form", clear_on_submit=False):
        username = st.text_input("Username", placeholder="Enter your username")
        password = st.text_input("Password", type="password", placeholder="Enter your password")

        remember_col, forgot_col = st.columns([1, 1])
        with remember_col:
            remember = st.checkbox("Remember me")
        with forgot_col:
            st.markdown('<div class="tdi-forgot"><a href="#">Forgot password?</a></div>', unsafe_allow_html=True)

        submitted = st.form_submit_button("Sign In →")

    if submitted:
        if not username or not password:
            st.error("Please enter both a username and password.")
        else:
            user = verify_login(username, password)
            if user:
                start_session(user)
                st.session_state["logged_in"] = True
                st.rerun()
            else:
                st.error("Invalid username or password. Please try again.")

else:
    st.markdown(f"""
    <div class="tdi-icon-circle"><div class="tdi-lock-badge">{SPARKLE_SVG}</div></div>
    <div class="tdi-card-hd">
      <div class="tdi-title">Create your account</div>
      <div class="tdi-sub-row">
        <span class="line left"></span>
        <span class="tdi-sub">Get your own personalized access to the news feed</span>
        <span class="line"></span>
      </div>
    </div>
    """, unsafe_allow_html=True)

    with st.form("signup_form", clear_on_submit=False):
        new_display_name = st.text_input("Full Name", placeholder="e.g., Priya Sharma")
        new_username = st.text_input("Choose a Username", placeholder="e.g., priya.sharma")
        new_password = st.text_input("Choose a Password", type="password", placeholder="At least 6 characters")
        confirm_password = st.text_input("Confirm Password", type="password", placeholder="Re-enter your password")
        signup_submitted = st.form_submit_button("Create Account →")

    if signup_submitted:
        if not new_username or not new_password:
            st.error("Please choose both a username and password.")
        elif new_password != confirm_password:
            st.error("Passwords do not match.")
        else:
            success, message = register_user(new_username, new_password, new_display_name)
            if success:
                st.success(f"{message} You can now sign in.")
                st.session_state["auth_mode"] = "signin"
            else:
                st.error(message)

# ──────────────────────────────────────────────────────────
# FEATURE STRIP
# ──────────────────────────────────────────────────────────
SHIELD_SVG = """<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#e0980f" stroke-width="2"><path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6l8-4z"/></svg>"""
CLOCK_SVG = """<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#e0980f" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>"""
GLOBE_SVG = """<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#e0980f" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.5 4 5.5 4 9s-1.5 6.5-4 9c-2.5-2.5-4-5.5-4-9s1.5-6.5 4-9z"/></svg>"""

st.markdown(f"""
<div class="tdi-features">
  <div class="tdi-feature">
    <div class="f-icon">{SHIELD_SVG}</div>
    <div><div class="f-title">Secure Access</div><div class="f-sub">Your data is protected</div></div>
  </div>
  <div class="tdi-feature">
    <div class="f-icon">{CLOCK_SVG}</div>
    <div><div class="f-title">Real-time Updates</div><div class="f-sub">Latest DC news &amp; insights</div></div>
  </div>
  <div class="tdi-feature">
    <div class="f-icon">{GLOBE_SVG}</div>
    <div><div class="f-title">Global Coverage</div><div class="f-sub">India &amp; worldwide</div></div>
  </div>
</div>
""", unsafe_allow_html=True)

st.markdown(
    "<div class='tdi-foot'>&#128274; PROTECTED ACCESS · DC INTELLIGENCE HUB</div>",
    unsafe_allow_html=True,
)
