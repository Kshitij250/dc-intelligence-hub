import os
from sqlalchemy import create_engine
from urllib.parse import quote_plus
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

# 1. Check if DATABASE_URL is available via Environment Variables (GitHub Actions or local set environment)
DATABASE_URL = os.environ.get("DATABASE_URL")

# 2. If not in environment variables, try Streamlit Cloud secrets
if not DATABASE_URL:
    try:
        import streamlit as st
        if "DATABASE_URL" in st.secrets:
            DATABASE_URL = st.secrets["DATABASE_URL"]
    except Exception:
        pass

# 3. Create engine based on whether we found a DATABASE_URL
if DATABASE_URL:
    # Check if it's Aiven / cloud (needs SSL connect args if required, or direct URL)
    connect_args = {}
    if "aivencloud.com" in DATABASE_URL or "ssl" in DATABASE_URL.lower():
        connect_args = {"ssl": {"fake_flag_to_enable_ssl": True}}
        
    engine = create_engine(DATABASE_URL, connect_args=connect_args)
else:
    # 4. Fallback for your local PC development (using local config)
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