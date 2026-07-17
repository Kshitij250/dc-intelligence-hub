import pandas as pd
from Database.db import get_engine

engine = get_engine()

def get_dashboard_metrics():

    metrics = {}

    metrics["competitors"] = int(
        pd.read_sql(
            "SELECT COUNT(*) AS total FROM competitors",
            engine
        )["total"][0]
    )

    metrics["tenders"] = int(
        pd.read_sql(
            "SELECT COUNT(*) AS total FROM tenders",
            engine
        )["total"][0]
    )

    metrics["technologies"] = int(
        pd.read_sql(
            "SELECT COUNT(*) AS total FROM technologies",
            engine
        )["total"][0]
    )

    metrics["opportunities"] = int(
        pd.read_sql(
            "SELECT COUNT(*) AS total FROM opportunities",
            engine
        )["total"][0]
    )

    return metrics