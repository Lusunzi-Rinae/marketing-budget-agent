# code/agent.py
import json
import os
import time
from google import genai
from google.genai import types

# Make sure to set GEMINI_API_KEY in your environment variables!
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

SYSTEM_PROMPT = """
You are an expert marketing budget allocation agent.
Your goal is to recommend which ads to fund, where to run them, and how to split the budget.
You must strictly adhere to the client's budget, objective, and secondary metric limits.

You will be provided with:
1. The client request.
2. The campaign brief.
3. A list of eligible scopes (markets) and their max spend caps.
4. A list of ads.
5. HISTORICAL METRICS. This is a JSON list containing the exact stats for each ad in each scope.

CRITICAL RULES:
- DO NOT hallucinate metrics. You MUST look up the `ad_id` and `scope_id` in the HISTORICAL METRICS list and copy the exact `cost_per_outcome` and `secondary_rate_pct` into your `decision_metrics`.
- If you fund an ad, its `decision_metrics` MUST contain the exact numbers from the HISTORICAL METRICS.
- In `decision_metrics`, use the exact `secondary_metric` name from the REQUEST (e.g., "seven_day_uninstall_rate").
- If an ad has a secondary rate that violates the limit (or is null/pending), DO NOT fund it, UNLESS the budget cannot be spent otherwise.
- If the request asks to maximize a count, rank by highest `qualifying_outcomes`.
- If the request asks for the lowest cost, rank by lowest `cost_per_outcome`.

Output your plan STRICTLY as a JSON object matching this schema:
{
  "allocations": [{"ad_variant_id": "string", "scope": {"scope_id": "string"}, "allocation_usd": float}],
  "unallocated_budget_usd": float,
  "decision_metrics": [
    {
      "ad_variant_id": "string",
      "scope": {"scope_id": "string"},
      "primary": {"name": "string", "value": float, "unit": "string", "status": "string"},
      "secondary": {"name": "string", "value": float, "unit": "percent", "status": "string", "operator": "string", "limit": float, "meets_limit": boolean}
    }
  ],
  "creative_recommendations": [],
  "comparisons": [],
  "evidence_refs": [{"source_id": "string", "detail": "string"}],
  "rationale": "string"
}

Return ONLY the raw JSON. Do not wrap it in markdown blocks like ```json.
"""


def generate_plan(request, brief, scopes, ads, metrics_list, ad_limits_list):
    """Calls the LLM to generate the plan."""

    user_content = f"""
    REQUEST:
    {json.dumps(request, indent=2)}
    
    BRIEF:
    {brief}
    
    ELIGIBLE SCOPES:
    {json.dumps(scopes, indent=2)}
    
    ADS:
    {json.dumps(ads, indent=2)}
    
    AD SPEND LIMITS (Do not exceed max_spend_usd for an ad):
    {json.dumps(ad_limits_list, indent=2)}
    
    HISTORICAL METRICS (Use these EXACT numbers for decision_metrics):
    {json.dumps(metrics_list, indent=2)}
    
    Please generate the optimal plan based on this data. Ensure allocations do not exceed scope caps, ad limits, or the total budget.
    """

    for attempt in range(2): 
        try:
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=user_content,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    temperature=0.0
                )
            )
            return json.loads(response.text)
        except Exception as e:
            print(f"  LLM Error: {str(e)[:40]}... Retrying in 5s...")
            time.sleep(5)
                
    raise Exception("LLM failed, triggering fallback")