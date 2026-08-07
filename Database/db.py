import os
import streamlit as st
from sqlalchemy import create_engine
from urllib.parse import quote_plus
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

# 1. Check if the app is running on Streamlit Cloud and has secrets configured
if "DATABASE_URL" in st.secrets:
    DATABASE_URL = st.secrets["DATABASE_URL"]
    # Create engine for Aiven Cloud with SSL enabled
    engine = create_engine(
        DATABASE_URL,
        connect_args={
            "ssl": {
                "fake_flag_to_enable_ssl": True
            }
        }
    )
else:
    # 2. Fallback for your local PC development (using your .env file)
    DB_USER = "root"
    DB_PASSWORD = quote_plus(os.environ.get("DB_PASSWORD", ""))
    DB_HOST = "localhost"
    DB_PORT = "3306"
    DB_NAME = "techno_intelligence" # or your local db name

    DATABASE_URL = (
        f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}"
        f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    engine = create_engine(DATABASE_URL)

def get_engine():
    return engine
