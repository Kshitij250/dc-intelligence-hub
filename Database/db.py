import os
from sqlalchemy import create_engine
from urllib.parse import quote_plus
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env"))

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