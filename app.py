import streamlit as st
import pandas as pd
from Database.db import get_engine

st.set_page_config(
    page_title="Techno Digital Opportunity Intelligence System",
    layout="wide"
)

st.title("🚀 Techno Digital Opportunity Intelligence System")

st.markdown("""
### Welcome

This platform provides:

- Competitor Intelligence
- Tender Intelligence
- Technology Intelligence
- Opportunity Tracking
- Future Forecasting
""")

st.divider()
st.subheader("📰 Live Intelligence Feed")

# Function to load data from your Aiven cloud database
@st.cache_data(ttl=300) # Refreshes data cache every 5 minutes
def load_scraped_data():
    try:
        engine = get_engine()
        # Change 'articles' to your actual MySQL table name if it differs
        query = "SELECT * FROM articles ORDER BY id DESC LIMIT 50"
        df = pd.read_sql(query, con=engine)
        return df
    except Exception as e:
        st.error(f"Error connecting to database: {e}")
        return pd.DataFrame()

# Load the data
df_articles = load_scraped_data()

if not df_articles.empty:
    st.success(f"Successfully loaded {len(df_articles)} latest records from the cloud database!")
    
    # Optional search bar to filter incoming news/intelligence
    search_term = st.text_input("🔍 Search intelligence feed...", "")
    if search_term:
        df_articles = df_articles[df_articles.apply(lambda row: row.astype(str).str.contains(search_term, case=False).any(), axis=1)]

    # Display records in clean expandable cards
    for index, row in df_articles.iterrows():
        title = row.get('title', 'Untitled Intelligence')
        source = row.get('source', 'Unknown Source')
        published_at = row.get('published_at', 'Recent')
        url = row.get('url', '#')
        content = row.get('content', row.get('description', 'No details available.'))

        with st.expander(f"📌 {title} — *Source: {source}*"):
            st.write(f"**Published Date:** {published_at}")
            st.write(content)
            if url and url != '#':
                st.markdown(f"[Open Original Link]({url})")
else:
    st.info("No data found in the database yet. Your automated scraper will populate this on its next scheduled run, or you can trigger it manually from GitHub Actions!")