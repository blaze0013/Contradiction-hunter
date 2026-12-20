# AGENTS.md

## Project
Contradiction Hunter: HackDay 2.0 challenge FOR07. Streamlit app + Python pipeline that extracts
facts from fictional witness statements, compares them, and flags possible inconsistencies
with side-by-side evidence. Full design: docs/ARCHITECTURE.md (read it before coding).

## Hard rules
- Use ONLY fictional/synthetic data. Never add real personal data.
- Never state or imply a flag is proof of wrongdoing. Use "possible inconsistency, needs human review".
- Every extracted fact must carry an exact source quote verified as a substring of the statement; drop it otherwise.
- LLM outputs must be validated with Pydantic models; handle malformed JSON gracefully.
- All LLM calls go through src/llm_client.py (cache + retry). No direct API calls elsewhere.
- Never read, print, or commit .env or API keys. Use environment variables via src/config.py.
- Python 3.11+, type hints, small functions, docstrings on public functions.
- Add or update pytest tests for every comparator and for the grounding check.

## Working style
- Work in small steps: implement one module, run its tests, then stop and summarize.
- Do not refactor unrelated files. Do not add dependencies without listing them in requirements.txt.
- After each task, report: files changed, how to run/verify, and what is next.

## Commands
- Install: pip install -r requirements.txt
- Tests: pytest -q
- Run app: streamlit run app/streamlit_app.py
- Run pipeline CLI: python -m src.pipeline data/cases/harbor_street/case.json
- Evaluate: python -m src.evaluate data/cases/harbor_street