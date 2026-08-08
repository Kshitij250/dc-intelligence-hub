import os
from sqlalchemy import create_engine
from urllib.parse import quote_plus
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

# 1. Always check environment variables first (this handles GitHub Actions & custom environments)
DATABASE_URL = os.environ.get("DATABASE_URL")

# 2. Only check Streamlit secrets if DATABASE_URL wasn't found in environment AND streamlit is installed/configured
if not DATABASE_URL:
    try:
        import streamlit as st
        if hasattr(st, "secrets") and "DATABASE_URL" in st.secrets:
            DATABASE_URL = st.secrets["DATABASE_URL"]
    except Exception:
        pass

# 3. Create engine based on the resolved DATABASE_URL
if DATABASE_URL:
    connect_args = {}
    if "aivencloud.com" in DATABASE_URL or "ssl" in DATABASE_URL.lower():
        connect_args = {"ssl": {"fake_flag_to_enable_ssl": True}}
        
    engine = create_engine(DATABASE_URL, connect_args=connect_args)
else:
    # 4. Fallback for local PC development
    DB_USER = "root"
    DB_PASSWORD = quote_plus(os.environ.get("DB_PASSWORD", ""))
    DB_HOST = "localhost"
    DB_PORT = "3306"
    DB_NAME = "techno_intelligence"

    DATABASE_URL = (
        f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}"
        f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    engine = create_engine(DATABASE_URL)

def get_engine():
    return engine