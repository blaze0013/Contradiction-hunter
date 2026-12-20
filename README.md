# Contradiction Hunter — HackDay 2.0 FOR07 (ForensicTech)

Contradiction Hunter is a Streamlit reviewer aid built for HackDay 2.0 challenge FOR07 (ForensicTech). It extracts atomic claims from **fictional witness statements**, grounds every claim to an exact source quote, normalizes times, quantities, locations, and entities, applies deterministic rule comparators, and uses a schema-validated LLM judge to surface possible inconsistencies alongside innocent explanations. **A flag is a lead, not proof — every item requires human review, and all data in this repository is fictional.**

## Features

- **Grounded fact extraction**: extracts structured claims and drops any claim whose `quote` is not an exact substring of the source statement.
- **Conservative normalization**: resolves incident-relative time windows, numbers/approximations, location hierarchies, and entity/pronoun aliases.
- **Rule-based comparators**: deterministic checks for `time`, `location`, `quantity`, `sequence`, `attribute`, and `presence` conflicts.
- **LLM judge with innocent explanations**: reviews candidate conflicts and returns a structured verdict, neutral explanation, and up to three possible innocent explanations.
- **Interactive Streamlit workspace**: Overview, Statements (highlighted excerpts), Flags, side-by-side Compare view, Timeline, persistent Review workflow (`Confirm`, `Dismiss`, `Needs follow-up`), Report export (Markdown, HTML, JSON), and Evaluation tab.

## Architecture

```mermaid
flowchart TD
    A["Case statements"] --> B["Segment sentences"]
    B --> C["LLM fact extraction"]
    C --> D["Grounding check (drop ungrounded)"]
    D --> E["Normalize (time, number, location, entity)"]
    E --> F["Candidate pairing"]
    F --> G["Rule comparators (time, location, quantity, sequence, attribute, presence)"]
    G --> H["LLM judge"]
    H --> I["Scoring and ranking"]
    I --> J["Streamlit UI (Overview, Statements, Flags, Compare, Timeline, Report, Evaluation) & Exports"]

    subgraph Gateway ["LLM Client (src/llm_client.py)"]
        K["SQLite disk cache + Pydantic validation"]
        L["Retry (429 / 5xx / JSON repair)"]
        M["TPM rate-limit throttle"]
    end

    C -.-> Gateway
    H -.-> Gateway
```

## Setup

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` to set `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` (any OpenAI-compatible provider endpoint works; no real keys are stored in the repository).

## Run

- **Streamlit UI** (Offline demo mode defaults to on and needs no API key):
  ```bash
  python -m streamlit run app/streamlit_app.py
  ```
- **Pipeline CLI**:
  ```bash
  python -m src.pipeline data/cases/harbor_street/case.json
  ```
  Add `--offline` to run against the hand-authored golden fixtures without an API key.
- **Tests**:
  ```bash
  pytest -q
  ```

## Honest Evaluation & Limits

- **Offline fixtures**: Evaluation on the bundled `harbor_street` and `harbor_street_natural` golden fixtures scores **8/8 planted contradictions** and **0/3 decoys flagged**. These offline fixtures are hand-authored demo data, not measured model outputs.
- **Live synthetic run**: A live run on the small synthetic natural-language case (`harbor_street_natural`) found **4 of 8 planted items** with **0 decoys flagged**. This is a small synthetic case, not a generalization benchmark.
- **Known limits & future work**:
  - Extraction coverage of late-statement facts under strict token budgets.
  - Location-aware pairing when statements mix implicit scene locations and explicit sub-locations.
  - Support for multilingual witness statements.

## Repository Structure

```text
app/            Streamlit UI and components (highlight, side-by-side, timeline, evaluation)
data/           Fictional cases (harbor_street, harbor_street_natural) and golden fixtures
docs/           Architecture notes
prompts/        System prompts for fact extraction and judge review
scripts/        Golden fixture generator (scripts/build_demo_fixtures.py)
src/            Pipeline, LLM gateway, normalization, pairing, comparators, scoring, reporting
tests/          Unit, grounding, comparator, diagnostics, and smoke tests
```

## Responsible Use

Contradiction Hunter is an assistive review tool for **fictional/synthetic training scenarios**. Flagged items indicate **possible inconsistencies that need human review**, never proof of deception or wrongdoing. Do not input real personal data or treat automated scores as investigative conclusions.
