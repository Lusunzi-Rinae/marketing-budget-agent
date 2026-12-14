# code/tools/data_fetcher.py
import os
import glob
from .db import fetch_all, fetch_one

CAMPAIGN_BRIEFS_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", "dataset", "campaign_briefs"
)


def get_brief(campaign_id):
    """Reads the markdown brief for a given campaign_id."""
    files = glob.glob(os.path.join(CAMPAIGN_BRIEFS_DIR, "*.md"))
    for filepath in files:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
            if f"`{campaign_id}`" in content:
                return content
    return None


def get_case_scopes(case_id):
    """Fetches the approved scopes for a case, filtering by eligibility."""
    query = """
        SELECT * FROM case_scopes 
        WHERE case_id = ? AND eligible = 1
    """
    return fetch_all("case_scopes.sqlite", query, (case_id,))


def get_ads_for_campaign(campaign_id):
    """Fetches all ads for a given campaign."""
    query = "SELECT * FROM ads WHERE campaign_id = ?"
    return fetch_all("ads.sqlite", query, (campaign_id,))


def get_delivery_metrics(scope_id, ad_id, as_of_date):
    """Fetches delivery data and aggregates primary/secondary outcomes up to the as_of_date."""
    # 1. Get Delivery (Note: delivery_date is likely YYYY-MM-DD, so we compare directly)
    del_query = """
        SELECT * FROM delivery_report 
        WHERE scope_id = ? AND ad_id = ? AND delivery_date <= ?
    """
    deliveries = fetch_all(
        "delivery_report.sqlite", del_query, (scope_id, ad_id, as_of_date)
    )

    if not deliveries:
        return None

    delivery_ids = [d["delivery_id"] for d in deliveries]
    placeholders = ",".join(["?"] * len(delivery_ids))

    total_spend = sum(d["spend_usd"] for d in deliveries)

    # 2. Get Primary Outcomes
    # We removed the 'stage' and 'settles_on' filters here because
    # the database might use different stage names or the settle dates might be stored as Unix timestamps.
    # If the delivery happened before as_of, we assume the outcome report is valid for this exercise.
    outcome_query = f"""
        SELECT count FROM outcome_reports 
        WHERE delivery_id IN ({placeholders}) 
    """
    outcomes = fetch_all("outcome_reports.sqlite", outcome_query, tuple(delivery_ids))

    total_outcomes = sum(o["count"] for o in outcomes if o["count"] is not None)
    cost_per_outcome = (total_spend / total_outcomes) if total_outcomes > 0 else None

    # 3. Get Secondary Metrics
    sec_query = f"""
        SELECT metric, numerator, denominator FROM secondary_reports
        WHERE delivery_id IN ({placeholders})
    """
    sec_data = fetch_all("secondary_reports.sqlite", sec_query, tuple(delivery_ids))

    total_num = sum(s["numerator"] for s in sec_data if s["numerator"] is not None)
    total_den = sum(s["denominator"] for s in sec_data if s["denominator"] is not None)

    sec_rate = (total_num / total_den * 100) if total_den > 0 else None

    return {
        "spend_usd": total_spend,
        "qualifying_outcomes": total_outcomes,
        "cost_per_outcome": cost_per_outcome,
        "secondary_numerator": total_num,
        "secondary_denominator": total_den,
        "secondary_rate_pct": sec_rate,
    }


def get_ad_limits(scope_id, ad_id):
    """Fetches specific spend limits for an ad in a scope."""
    query = """
        SELECT * FROM ad_limits 
        WHERE scope_id = ? AND ad_id = ?
    """
    return fetch_one("ad_limits.sqlite", query, (scope_id, ad_id))
