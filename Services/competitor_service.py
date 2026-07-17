import pandas as pd
from Database.db import get_engine

engine = get_engine()

def get_all_competitors():

    query = """
    SELECT
        company_name AS Company,
        website AS Website,
        headquarters AS Headquarters
    FROM competitors
    ORDER BY company_name
    """

    return pd.read_sql(query, engine)


def get_competitor_count():

    query = """
    SELECT COUNT(*) AS total
    FROM competitors
    """

    return int(
        pd.read_sql(query, engine)["total"][0]
    )


def get_competitor_events():

    query = """
    SELECT
        c.company_name AS Competitor,
        ce.event_type AS Event_Type,
        ce.title AS Event,
        ce.impact_level AS Impact,
        ce.event_date AS Date

    FROM competitor_events ce

    JOIN competitors c
    ON ce.competitor_id = c.id

    ORDER BY ce.event_date DESC
    """

    return pd.read_sql(query, engine)