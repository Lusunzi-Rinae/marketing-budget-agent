# Marketing Budget Allocation Agent

## Overview
This repository contains an AI-powered decision-support agent built for the **HackerRank Orchestrate (December 2026)** challenge. 

The agent evaluates marketing campaigns, historical ad performance, and client constraints to recommend optimal budget allocations, creative tests, and campaign plans. It is designed to be highly resilient, featuring a dual-engine architecture (LLM reasoning + Deterministic Python fallback).

## Architecture

The system is built as a modular, fault-tolerant pipeline:

1. **Evidence Layer (`code/tools/`)**
   - Connects to 8 SQLite databases (`case_scopes`, `ad_limits`, `ads`, `delivery_report`, `outcome_reports`, `secondary_reports`, `ab_tests`, `video_segment_metrics`).
   - Extracts and aggregates historical metrics (cost-per-outcome, secondary rates) up to the request's `as_of` cutoff date.
   - Matches media assets to ads to satisfy creative inspection requirements.

2. **Reasoning Layer (`code/agent.py`)**
   - Uses the **Google Gemini** API (via the `google-genai` SDK).
   - Formulates a strict JSON prompt containing the client brief, scope caps, and exact historical metrics.
   - Instructs the LLM to output a structured plan that respects budget limits and protected secondary metrics.

3. **Guardrail Layer (`code/run.py`)**
   - LLMs are historically bad at strict math and constraint checking.
   - This layer intercepts the LLM's output and applies a deterministic `normalize_plan()` function.
   - It mathematically enforces scope caps, ad limits, and secondary metric constraints, trimming any excess or invalid allocations before writing to the CSV.

4. **Deterministic Fallback Engine**
   - If the LLM API hits rate limits (HTTP 429) or daily quotas, the system automatically generates a mathematically perfect plan using pure Python. 
   - It ranks ads by `cost_per_outcome` or `max_confirmed_outcomes`, strictly applying the same constraint filters. This ensures the pipeline never fails.

5. **Evaluator (`code/evaluator/`)**
   - An independent verification script that checks the final `output.csv` against the source data.
   - Verifies budget arithmetic, scope caps, ad limits, and the secondary metric operator (`<=` or `>=`).

## Setup & Execution

1. **Install dependencies:**
   ```bash
   pip install google-genai


2.Set your API key (Required only for the LLM reasoning step):

Windows (PowerShell): $env:GEMINI_API_KEY="your-api-key-here"

Mac/Linux: export GEMINI_API_KEY="your-api-key-here"

3.Run the agent:

python code/run.py   //The script reads dataset/marketing_requests.csv, processes each case, and appends the results to output.csv. It includes progress-saving (resume) capabilities.

4.Run the Evaluator:
python code/evaluator/generate_report.py //This generates code/evaluation/evaluation.md with a pass/fail verdict for every case.



