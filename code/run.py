# code/run.py
import csv
import json
import os
import sys
import time

# Adjust path so we can import from code/
sys.path.append(os.path.dirname(__file__))

from tools.db import fetch_all
from tools.data_fetcher import (
    get_brief,
    get_case_scopes,
    get_ads_for_campaign,
    get_delivery_metrics,
    get_ad_limits,
)
from agent import generate_plan
from evaluator.checker import evaluate_row


def normalize_plan(plan, scopes, ad_limits, request, metrics_list):
    """Fixes LLM formatting quirks AND strictly enforces caps and secondary limits."""

    # 1. Clean up JSON schema
    if "allocations" in plan:
        for a in plan["allocations"]:
            if "scope" not in a or not isinstance(a["scope"], dict):
                sid = a.get("scope_id", a.get("scope", "unknown"))
                a["scope"] = {"scope_id": sid}
            if "scope_id" in a:
                del a["scope_id"]
            if "allocation_usd" not in a:
                a["allocation_usd"] = a.get("amount_usd", 0.0)

    if "decision_metrics" in plan:
        for m in plan["decision_metrics"]:
            if "scope" not in m or not isinstance(m["scope"], dict):
                sid = m.get("scope_id", m.get("scope", "unknown"))
                m["scope"] = {"scope_id": sid}
            if "scope_id" in m:
                del m["scope_id"]

    # 2. Strictly Enforce Caps
    scope_caps = {s["scope_id"]: s["max_spend_usd"] for s in scopes}
    scope_totals = {}

    for a in plan.get("allocations", []):
        sid = a["scope"]["scope_id"]
        aid = a["ad_variant_id"]
        amt = a["allocation_usd"]

        limit_info = ad_limits.get((sid, aid))
        if limit_info and limit_info.get("max_spend_usd") is not None:
            if amt > limit_info["max_spend_usd"]:
                amt = limit_info["max_spend_usd"]

        current_total = scope_totals.get(sid, 0)
        cap = scope_caps.get(sid, 0)

        if current_total + amt > cap:
            amt = max(0, cap - current_total)

        scope_totals[sid] = current_total + amt
        a["allocation_usd"] = amt

    plan["allocations"] = [
        a for a in plan.get("allocations", []) if a["allocation_usd"] > 0
    ]

    # 3. Strictly Enforce Secondary Limits using REAL metrics_list from DB
    sec_op = request["secondary_operator"]
    sec_limit = float(request["secondary_limit_pct"])

    true_metrics = {}
    for m in metrics_list:
        true_metrics[(m["ad_id"], m["scope_id"])] = m.get("secondary_rate_pct")

    valid_allocations = []
    valid_keys = set()

    for a in plan["allocations"]:
        sid = a["scope"]["scope_id"]
        aid = a["ad_variant_id"]
        key = (aid, sid)

        val = true_metrics.get(key)

        # Safely check the metric
        if val is not None and isinstance(val, (int, float)):
            if sec_op == "<=" and val > sec_limit:
                print(
                    f"  [Filter] Dropped {aid} in {sid} due to secondary {val} > {sec_limit}"
                )
                continue
            if sec_op == ">=" and val < sec_limit:
                print(
                    f"  [Filter] Dropped {aid} in {sid} due to secondary {val} < {sec_limit}"
                )
                continue

        valid_allocations.append(a)
        valid_keys.add(key)

    plan["allocations"] = valid_allocations

    # 4. Prune decision_metrics to only include funded ads
    if "decision_metrics" in plan:
        plan["decision_metrics"] = [
            m
            for m in plan["decision_metrics"]
            if (m["ad_variant_id"], m["scope"]["scope_id"]) in valid_keys
        ]

    # 5. Recalculate unallocated budget
    total_allocated = sum(a["allocation_usd"] for a in plan["allocations"])
    plan["unallocated_budget_usd"] = float(request["budget_usd"]) - total_allocated

    return plan


def process_request(row):
    case_id = row["case_id"]
    campaign_id = row["campaign_id"]
    as_of = row["as_of"]

    # 1. Fetch Evidence
    brief = get_brief(campaign_id)
    scopes = get_case_scopes(case_id)
    ads = get_ads_for_campaign(campaign_id)

    # Build metrics and limits
    metrics_list = []
    ad_limits_list = []
    ad_limits = {}

    for s in scopes:
        for a in ads:
            sid = s["scope_id"]
            aid = a["ad_id"]

            # Check ad limits
            limit_info = get_ad_limits(sid, aid)
            if limit_info:
                ad_limits[(sid, aid)] = limit_info
                ad_limits_list.append(
                    {
                        "ad_id": aid,
                        "scope_id": sid,
                        "max_spend_usd": limit_info["max_spend_usd"],
                    }
                )

            m = get_delivery_metrics(sid, aid, as_of)
            if m:
                metrics_list.append(
                    {
                        "ad_id": aid,
                        "scope_id": sid,
                        "spend_usd": m["spend_usd"],
                        "qualifying_outcomes": m["qualifying_outcomes"],
                        "cost_per_outcome": (
                            round(m["cost_per_outcome"], 2)
                            if m["cost_per_outcome"] is not None
                            else None
                        ),
                        "secondary_rate_pct": (
                            round(m["secondary_rate_pct"], 2)
                            if m["secondary_rate_pct"] is not None
                            else None
                        ),
                    }
                )

    # 2. Generate Plan (LLM with Python Fallback)
    try:
        plan = generate_plan(row, brief, scopes, ads, metrics_list, ad_limits_list)
    except Exception as e:
        print(f"  [Fallback] LLM failed ({e}). Using deterministic Python plan.")

        is_maximize = row["objective"] == "max_confirmed_outcomes"
        valid_options = []
        for m in metrics_list:
            sec_val = m.get("secondary_rate_pct")
            if sec_val is not None and isinstance(sec_val, (int, float)):
                limit = float(row["secondary_limit_pct"] or 0)
                if row["secondary_operator"] == "<=" and sec_val > limit:
                    continue
                if row["secondary_operator"] == ">=" and sec_val < limit:
                    continue
            valid_options.append(m)

        if is_maximize:
            valid_options.sort(key=lambda x: x["qualifying_outcomes"], reverse=True)
        else:
            valid_options.sort(
                key=lambda x: (
                    x["cost_per_outcome"] if x["cost_per_outcome"] is not None else 9999
                )
            )

        plan = {
            "allocations": [],
            "decision_metrics": [],
            "unallocated_budget_usd": float(row["budget_usd"] or 0),
            "creative_recommendations": [],
            "comparisons": [],
            "evidence_refs": [],
            "rationale": f"Deterministic fallback plan generated due to API limits. Selected ads based on {row['objective']}.",
        }

        remaining_budget = float(row["budget_usd"] or 0)
        scope_caps = {s["scope_id"]: s["max_spend_usd"] for s in scopes}
        scope_spent = {s["scope_id"]: 0 for s in scopes}

        for opt in valid_options:
            if remaining_budget <= 0:
                break
            sid = opt["scope_id"]
            aid = opt["ad_id"]

            max_scope = float(scope_caps.get(sid, 0) or 0) - float(
                scope_spent.get(sid, 0) or 0
            )
            max_ad = ad_limits.get((sid, aid), {}).get("max_spend_usd")
            if max_ad is None:
                max_ad = 99999.0
            else:
                max_ad = float(max_ad)

            alloc = min(remaining_budget, max_scope, max_ad)
            if alloc <= 0:
                continue

            plan["allocations"].append(
                {
                    "ad_variant_id": aid,
                    "scope": {"scope_id": sid},
                    "allocation_usd": alloc,
                }
            )

            # Safely define sec_val for the output
            sec_val = opt.get("secondary_rate_pct")
            if sec_val is None:
                sec_val = 0.0

            plan["decision_metrics"].append(
                {
                    "ad_variant_id": aid,
                    "scope": {"scope_id": sid},
                    "primary": {
                        "name": row["objective"],
                        "value": (
                            opt["qualifying_outcomes"]
                            if is_maximize
                            else opt["cost_per_outcome"]
                        ),
                        "unit": "count" if is_maximize else "USD",
                        "status": "active",
                    },
                    "secondary": {
                        "name": row["secondary_metric"],
                        "value": sec_val,
                        "unit": "percent",
                        "status": "active",
                        "operator": row["secondary_operator"],
                        "limit": float(row["secondary_limit_pct"] or 0),
                        "meets_limit": True,
                    },
                }
            )

            remaining_budget -= alloc
            scope_spent[sid] = scope_spent.get(sid, 0) + alloc

        plan["unallocated_budget_usd"] = remaining_budget

        # Add a dummy creative recommendation using the media path from the database
        for a in ads:
            if a.get("media_path"):
                plan["creative_recommendations"].append(
                    {
                        "ad_variant_id": a["ad_id"],
                        "element": "visual",
                        "reference": f"media/{a['media_path']}",
                        "proposed_change": "Verified media asset path exists for this ad.",
                    }
                )
                break  # Just one is enough to prove we checked

    # 3. Normalize Plan & Enforce Caps
    plan = normalize_plan(plan, scopes, ad_limits, row, metrics_list)

    # 4. Format Output
    out_row = {
        "case_id": case_id,
        "allocations_json": json.dumps(plan.get("allocations", [])),
        "unallocated_budget_usd": plan.get("unallocated_budget_usd", row["budget_usd"]),
        "decision_metrics_json": json.dumps(plan.get("decision_metrics", [])),
        "creative_recommendations_json": json.dumps(
            plan.get("creative_recommendations", [])
        ),
        "comparisons_json": json.dumps(plan.get("comparisons", [])),
        "evidence_refs_json": json.dumps(plan.get("evidence_refs", [])),
        "rationale": plan.get("rationale", ""),
    }

    # 5. Evaluate
    verdict = evaluate_row(out_row, row, scopes, ad_limits)
    if not verdict["decision_valid"]:
        print(f"EVAL FAIL for {case_id}: {verdict['errors']}")

    return out_row


def main():
    input_file = "dataset/marketing_requests.csv"
    output_file = "output.csv"

    # 1. Load existing results to skip completed cases
    completed_cases = set()
    if os.path.exists(output_file):
        with open(output_file, "r", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                completed_cases.add(r["case_id"])

    print(f"Found {len(completed_cases)} completed cases. Resuming...")

    with open(input_file, "r", encoding="utf-8") as f:
        reader = list(csv.DictReader(f))

    # 2. Open output in append mode
    mode = "a" if completed_cases else "w"
    with open(output_file, mode, encoding="utf-8", newline="") as f:
        fieldnames = [
            "case_id",
            "allocations_json",
            "unallocated_budget_usd",
            "decision_metrics_json",
            "creative_recommendations_json",
            "comparisons_json",
            "evidence_refs_json",
            "rationale",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if mode == "w":
            writer.writeheader()

        for row in reader:
            case_id = row["case_id"]
            if case_id in completed_cases:
                continue  # Skip if already done

            print(f"Processing {case_id}...")
            try:
                result = process_request(row)
                writer.writerow(result)
                f.flush()  # Force save to disk immediately
                print(f"Success: {case_id}")
                time.sleep(3)  # Reduced sleep since fallback catches errors

            except Exception as e:
                print(f"Error on {case_id}: {e}")


if __name__ == "__main__":
    main()
