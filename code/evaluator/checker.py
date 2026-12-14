# code/evaluator/checker.py
import json


def evaluate_row(row, request, scopes, ad_limits):
    """
    Evaluates a single output row against the request constraints.
    Returns a dict of verdicts.
    """
    verdicts = {
        "evidence_valid": False,
        "reasoning_valid": False,
        "decision_valid": False,
        "errors": [],
    }

    try:
        allocs = json.loads(row["allocations_json"]) if row["allocations_json"] else []
        metrics = (
            json.loads(row["decision_metrics_json"])
            if row["decision_metrics_json"]
            else []
        )
        unalloc = float(row["unallocated_budget_usd"])
    except json.JSONDecodeError as e:
        verdicts["errors"].append(f"JSON Parse Error: {e}")
        return verdicts

    budget = float(request["budget_usd"])
    sec_op = request["secondary_operator"]
    sec_limit = float(request["secondary_limit_pct"])

    # --- 1. DECISION EVAL ---
    # A. Budget check
    total_alloc = sum(a["allocation_usd"] for a in allocs)
    if abs((total_alloc + unalloc) - budget) > 0.01:
        verdicts["errors"].append(
            f"Budget mismatch: Alloc {total_alloc} + Unalloc {unalloc} != {budget}"
        )
        return verdicts

    # B. Scope caps & Ad limits
    scope_caps = {s["scope_id"]: s["max_spend_usd"] for s in scopes}
    scope_totals = {}

    for a in allocs:
        sid = a["scope"]["scope_id"]
        aid = a["ad_variant_id"]
        amt = a["allocation_usd"]

        scope_totals[sid] = scope_totals.get(sid, 0) + amt

        # Check ad limit
        limit_info = ad_limits.get((sid, aid))
        if limit_info and amt > limit_info["max_spend_usd"]:
            verdicts["errors"].append(
                f"Ad {aid} allocated {amt} exceeds ad limit {limit_info['max_spend_usd']}"
            )
            return verdicts

    for sid, total in scope_totals.items():
        if sid in scope_caps and total > scope_caps[sid]:
            verdicts["errors"].append(
                f"Scope {sid} total {total} exceeds cap {scope_caps[sid]}"
            )
            return verdicts

      # C. Secondary metric limits
    for m in metrics:
        sec = m.get("secondary") or {}
        if sec.get("name") == request["secondary_metric"]:
            val = sec.get("value")
            if val is not None and isinstance(val, (int, float)):
                if sec_op == "<=" and val > sec_limit:
                    verdicts["errors"].append(
                        f"Secondary {sec['name']} {val} > limit {sec_limit}"
                    )
                    return verdicts
                if sec_op == ">=" and val < sec_limit:
                    verdicts["errors"].append(
                        f"Secondary {sec['name']} {val} < limit {sec_limit}"
                    )
                    return verdicts

    verdicts["decision_valid"] = True

    # --- 2. REASONING EVAL (Basic check) ---
    # Verify that if an allocation was made, it has a corresponding metric
    alloc_ads = set((a["ad_variant_id"], a["scope"]["scope_id"]) for a in allocs)
    metric_ads = set((m["ad_variant_id"], m["scope"]["scope_id"]) for m in metrics)

    if not alloc_ads.issubset(metric_ads):
        verdicts["errors"].append(
            f"Missing metrics for allocated ads: {alloc_ads - metric_ads}"
        )
        return verdicts

    verdicts["reasoning_valid"] = True

    # --- 3. EVIDENCE EVAL (Basic check) ---
    # Ensure evidence refs is a valid JSON list
    try:
        ev = json.loads(row["evidence_refs_json"])
        if not isinstance(ev, list):
            raise ValueError("Not a list")
    except Exception as e:
        verdicts["errors"].append(f"Bad evidence refs: {e}")
        return verdicts

    verdicts["evidence_valid"] = True
    return verdicts
