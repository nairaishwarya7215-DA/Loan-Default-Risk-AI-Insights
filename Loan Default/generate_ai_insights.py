# ==============================================================
# generate_ai_insights.py  -  run this on YOUR laptop only:
#     python generate_ai_insights.py
# --------------------------------------------------------------
# 1. Calculates the default rate of every segment (like SQL GROUP BY)
# 2. Sends ONLY these segment totals to Claude (no customer rows)
# 3. Claude writes an insight + recommended action for each segment
#    and a short executive summary
# 4. Saves data/ai_insights.csv and data/ai_summary.csv; push them to
#    GitHub and Power BI reads them from there (anyone can refresh)
#
# Needs: pandas + anthropic installed, and the API key saved as the
# Windows environment variable ANTHROPIC_API_KEY (never in this file).
# ==============================================================

import json
import os
from datetime import date

import anthropic
import pandas as pd

# ---------- 1. Settings ----------
# Files are found next to this script, so no folder path is needed
PROJECT_FOLDER = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(PROJECT_FOLDER, "data", "loan_train_clean.csv")
AI_MODEL = "claude-haiku-4-5-20251001"     # small, fast, low-cost model

DIMENSIONS = {                              # column in the data -> name shown
    "income_band": "Income",
    "job_tenure_band": "Job tenure",
    "experience_band": "Experience",
    "profession": "Profession",
    "state": "State",
}

AI_RULES = """You are a credit risk analyst at an Indian retail lender.
Use ONLY the numbers provided. Do not invent facts. Never recommend
rejecting applicants based on personal traits such as age, gender or
marital status. Write in plain English."""


# ---------- 2. Calculate default rates for every segment ----------
data = pd.read_csv(DATA_FILE)
data.columns = data.columns.str.lower()
portfolio_rate = data["risk_flag"].mean()

tables = []
for column, dimension in DIMENSIONS.items():
    segment = (data.groupby(column)["risk_flag"]
               .agg(applicants="count", defaulters="sum")
               .reset_index()
               .rename(columns={column: "segment"}))
    segment["dimension"] = dimension
    tables.append(segment)

ai_insights = pd.concat(tables, ignore_index=True)
ai_insights["segment"] = ai_insights["segment"].astype(str)
ai_insights["default_rate"] = ai_insights["defaulters"] / ai_insights["applicants"]
ai_insights["portfolio_rate"] = portfolio_rate
ai_insights["risk_lift"] = ai_insights["default_rate"] / portfolio_rate

# Risk level is set by a fixed rule (not by the AI), so it is consistent:
# 10% or more above the average = High, 10% or more below = Low
def risk_level(lift):
    if lift >= 1.10:
        return "High"
    if lift <= 0.90:
        return "Low"
    return "Medium"

ai_insights["risk_level"] = ai_insights["risk_lift"].apply(risk_level)
ai_insights["risk_order"] = ai_insights["risk_level"].map({"High": 1, "Medium": 2, "Low": 3})
ai_insights["risk_colour"] = ai_insights["risk_level"].map(
    {"High": "#F7C1C1", "Medium": "#FAC775", "Low": "#C0DD97"})


# ---------- 3. Ask Claude to explain the numbers ----------
# The key is read from OUTSIDE this script, so it is never saved in the .pbix:
# first from the Windows environment variable, otherwise from a text file
# in your user folder (C:\Users\<you>\anthropic_key.txt), not in the project.
api_key = os.environ.get("ANTHROPIC_API_KEY")
if not api_key:
    key_file = os.path.join(os.path.expanduser("~"), "anthropic_key.txt")
    with open(key_file) as f:
        api_key = f.read().strip()

client = anthropic.Anthropic(api_key=api_key)

def ask_claude(prompt, max_tokens):
    response = client.messages.create(
        model=AI_MODEL, max_tokens=max_tokens,
        system=AI_RULES, messages=[{"role": "user", "content": prompt}])
    return response.content[0].text

def numbers_as_text(table):
    return "\n".join(
        f"{row.segment}: default rate {row.default_rate:.2%}, "
        f"{row.applicants:,} applicants, risk level {row.risk_level}"
        for row in table.itertuples())

ai_insights["ai_insight"] = "AI insight not available. Refresh to try again."
ai_insights["recommended_action"] = ""

for dimension in DIMENSIONS.values():
    rows = ai_insights[ai_insights["dimension"] == dimension]
    prompt = f"""Portfolio default rate: {portfolio_rate:.2%}.
Default rates by {dimension}:
{numbers_as_text(rows)}

For EVERY segment above, in the SAME ORDER, copying each segment name exactly, return a JSON list only, no other text, like:
[{{"segment": "...", "insight": "max 25 words comparing it with the portfolio rate", "action": "max 8 words"}}]"""
    reply = ""
    try:
        reply = ask_claude(prompt, max_tokens=8000)
        answers = json.loads(reply[reply.find("["): reply.rfind("]") + 1])
        # Claude answers in the same order as the list we sent, so match by
        # position (1st answer = 1st segment). This works even if Claude
        # writes a name slightly differently, e.g. "0-2 years" for "0-2 yrs".
        if len(answers) == len(rows):
            for index, answer in zip(rows.index, answers):
                ai_insights.loc[index, "ai_insight"] = answer["insight"]
                ai_insights.loc[index, "recommended_action"] = answer["action"]
            matched = len(rows)
        else:
            # Different count: fall back to matching by name
            matched = 0
            for answer in answers:
                match = (ai_insights["dimension"] == dimension) & \
                        (ai_insights["segment"].str.strip().str.lower()
                         == str(answer["segment"]).strip().lower())
                ai_insights.loc[match, "ai_insight"] = answer["insight"]
                ai_insights.loc[match, "recommended_action"] = answer["action"]
                matched += int(match.sum())
        print(f"{dimension}: {matched} of {len(rows)} segments got an AI insight")
    except Exception as error:
        # Show what went wrong, but keep going so the other dimensions still run
        print(f"{dimension}: FAILED - {type(error).__name__}: {error}")
        print("   Start of Claude's reply:", reply[:300].replace("\n", " "))

# One executive summary for the whole portfolio
summary_prompt = f"""Portfolio default rate: {portfolio_rate:.2%}.
{chr(10).join(f"--- {d} ---{chr(10)}{numbers_as_text(ai_insights[ai_insights['dimension'] == d])}" for d in DIMENSIONS.values())}

Write an executive summary in under 90 words with three parts:
Top risks: ... Safest segments: ... Recommended actions: ..."""
try:
    summary_text = ask_claude(summary_prompt, max_tokens=400)
except Exception as error:
    print(f"Summary: FAILED - {type(error).__name__}: {error}")
    summary_text = "AI summary not available. Refresh to try again."

today = date.today().isoformat()
ai_insights["generated_at"] = today
ai_summary = pd.DataFrame({"summary": [summary_text], "generated_at": [today]})


# ---------- 4. Save the results (push these 2 files to GitHub) ----------
ai_insights.to_csv(os.path.join(PROJECT_FOLDER, "data", "ai_insights.csv"), index=False)
ai_summary.to_csv(os.path.join(PROJECT_FOLDER, "data", "ai_summary.csv"), index=False)

print(f"Done: {len(ai_insights)} segments saved to data/ai_insights.csv")
print("Missing AI insights:", (ai_insights['ai_insight'].str.startswith('AI insight not')).sum())
