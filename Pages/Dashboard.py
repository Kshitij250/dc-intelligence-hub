import streamlit as st
from Services.dashboard_service import get_dashboard_metrics

metrics = get_dashboard_metrics()

st.title("📊 Dashboard")

col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Competitors", metrics["competitors"])

with col2:
    st.metric("Tenders", metrics["tenders"])

with col3:
    st.metric("Technologies", metrics["technologies"])

with col4:
    st.metric("Opportunities", metrics["opportunities"])

st.divider()

st.success("Database Connected Successfully")