# Contradiction Hunter: Architecture, Workflow & Handoff Doc

> Project for **HackDay 2.0 (DECODEP)**, challenge **FOR07: Contradiction Hunter, Cross-Statement Fact Checker** (ForensicTech track).
> Hackathon: 19-20 Dec 2026, 24-hour online. Problem statements released 19 Dec, 10:00 AM IST.
> This file is the single source of truth. Paste it into a new chat or into the repo root so any assistant or coding agent understands the project.

---

## 0. How to use this document

- **New chat with Claude/other LLM:** paste this whole file, then use the prompt in section 17.2.
- **Codex CLI in VS Code:** save as `docs/ARCHITECTURE.md` and also create `AGENTS.md` (template in section 17.1). Then run the phase prompts in section 17.3 one at a time.
- Build **one phase at a time**, run and verify, then move on.

---

## 1. Challenge statement (verbatim from the official PDF)

**FOR07 Contradiction Hunter - Cross-Statement Fact Checker**

- **Problem:** Reports may contain inconsistent dates, locations, quantities or sequences that require careful comparison.
- **Suggested features:** Extract facts from fictional statements; flag potential inconsistencies; show original excerpts side by side. **Do not treat a model flag as proof of wrongdoing.**

### Hackathon rules that constrain us

| Rule | Implication |
|---|---|
| Any language, framework or AI tool | Python + Streamlit + LLM API is fine |
| Use synthetic / fictional data only | Our case files are 100% invented; no real names, evidence or credentials |
| ForensicTech prototypes must use dummy data | Show a visible "FICTIONAL DATA" badge in the UI |
| Prioritize a functional core feature and clear demonstration | Core = extract, compare, flag, side-by-side. Everything else is polish |
| Suggested features are guidance, not a checklist | We may add extras (timeline, review workflow) but the core must be rock solid |
| Private repo OK if judges get access | Keep repo clean either way |
| Mandatory 7-slide PPT | See section 14 |

### Judging criteria (design every decision against these)

Problem understanding, innovation, technical implementation, usability, impact, scalability, presentation clarity.

---

## 2. Product concept

**One-liner:** *A reviewer-assist tool that reads multiple fictional witness statements about one case, extracts structured facts with exact source quotes, and surfaces possible inconsistencies side by side, with transparent reasoning and an explicit human-review step.*

### Target users
- Investigators and case analysts reviewing many statements.
- Legal-aid / paralegal teams doing first-pass consistency checks.
- Compliance and HR investigators comparing accounts.

### Design principles (these are also our differentiators)

1. **A flag is a lead, not a verdict.** Every flag says "possible inconsistency, needs human review". Never use words like "lying", "false" or "guilty".
2. **Evidence-grounded.** Every extracted fact stores the exact quote and character offsets. If the quote cannot be found in the source text, the fact is discarded (anti-hallucination guard).
3. **Explainable.** Each contradiction shows the rule that triggered it, the normalized values compared, and a plain-language reason.
4. **Calibrated uncertainty.** Hedged language ("around 9", "I think") lowers confidence; vague times are compared with tolerance windows, not exact equality.
5. **Human in the loop.** Reviewers can confirm, dismiss or mark "needs follow-up", and export a report.
6. **Reproducible demo.** LLM calls are cached so the demo works even if the API is slow or down.

---

## 3. High-level architecture

```
                         +-----------------------------+
                         |        Streamlit UI         |
                         | Case | Statements | Flags   |
                         | Side-by-side | Timeline     |
                         | Review actions | Export     |
                         +--------------+--------------+
                                        |
                                        v
+-------------+    +--------------------+--------------------+
| Case loader | -> |            Pipeline Orchestrator         |
| (JSON/TXT)  |    |  (src/pipeline.py, one call per case)    |
+-------------+    +--------------------+--------------------+
                                        |
     +----------------+-----------------+------------------+------------------+
     v                v                 v                  v                  v
 1. Segment      2. Extract        3. Normalize      4. Candidate        5. Compare
 sentences  ->   facts (LLM,   ->  time / number ->  pairing        ->   (deterministic
 + offsets       JSON schema)      / location /      across             rule engine)
                                   entity            statements
                                                          |
                                                          v
                                               6. LLM Judge (verify,
                                                  explain, rate severity)
                                                          |
                                                          v
                                               7. Score + dedupe + rank
                                                          |
                                                          v
                                               8. Store (SQLite / JSON)
                                                          |
                                                          v
                                               9. Report export (MD/JSON/HTML)

Cross-cutting: LLM client wrapper (retry + cache + JSON repair), config, logging,
               evaluation harness (ground truth for planted contradictions)
```

### Why this shape
- **Hybrid (LLM + rules)** beats LLM-only: rules give precision and explainability; the LLM gives language understanding and handles paraphrase. This is our main technical-implementation story.
- The LLM never decides alone. It *extracts* and *verifies*; the deterministic engine *proposes* conflicts.

---

## 4. Tech stack

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.11+ | |
| UI | Streamlit | Fast, polished with custom CSS |
| LLM | OpenAI-compatible chat API (e.g. Groq or any provider) behind `llm_client.py` | Provider is swappable via env vars |
| Validation | Pydantic v2 | Strict schemas for LLM JSON |
| Date/time | `dateparser`, `python-dateutil` | Fuzzy human time to datetime |
| Fuzzy match | `rapidfuzz` | Location/entity canonicalization |
| Charts | Plotly | Timeline view |
| Storage | SQLite (`sqlite3`) or JSON files | LLM cache + review decisions |
| Tests | `pytest` | Comparators and evaluation harness |
| Export | Jinja2 to Markdown/HTML | Optional PDF later |

Environment variables (store in a git-ignored `.env`, commit only `.env.example`):

```
LLM_BASE_URL=
LLM_API_KEY=
LLM_MODEL=
LLM_TIMEOUT_SECONDS=60
CACHE_PATH=.cache/llm_cache.sqlite
OFFLINE_MODE=false   # true = use only cached/golden extraction files
```

---

## 5. Repository structure

```
contradiction-hunter/
├─ AGENTS.md                      # instructions for Codex CLI
├─ README.md
├─ requirements.txt
├─ .env.example
├─ .gitignore
├─ docs/
│  ├─ ARCHITECTURE.md             # this file
│  └─ DEMO_SCRIPT.md
├─ data/
│  ├─ cases/
│  │  └─ harbor_street/
│  │     ├─ case.json             # metadata + statements
│  │     └─ ground_truth.json     # planted contradictions
│  └─ golden/                     # cached extraction results for offline demo
├─ src/
│  ├─ config.py
│  ├─ models.py                   # Pydantic schemas
│  ├─ llm_client.py               # wrapper: retry, cache, JSON repair
│  ├─ segment.py                  # sentence splitting with offsets
│  ├─ extract.py                  # LLM fact extraction + grounding check
│  ├─ normalize.py                # time, number, location, entity canonicalization
│  ├─ candidates.py               # candidate pair generation
│  ├─ comparators/
│  │  ├─ __init__.py
│  │  ├─ time_cmp.py
│  │  ├─ location_cmp.py
│  │  ├─ quantity_cmp.py
│  │  ├─ sequence_cmp.py
│  │  └─ attribute_cmp.py
│  ├─ judge.py                    # LLM verification + explanation
│  ├─ scoring.py                  # confidence + severity + ranking
│  ├─ pipeline.py                 # orchestrates everything
│  ├─ storage.py                  # review decisions, cache access
│  ├─ report.py                   # export
│  └─ evaluate.py                 # precision/recall vs ground truth
├─ app/
│  ├─ streamlit_app.py            # entry point
│  ├─ components/
│  │  ├─ highlight.py             # HTML highlighting of quotes
│  │  ├─ side_by_side.py
│  │  ├─ timeline.py
│  │  └─ styles.css
│  └─ pages/                      # optional multipage
├─ prompts/
│  ├─ extract_facts.md
│  └─ judge_contradiction.md
└─ tests/
   ├─ test_time_cmp.py
   ├─ test_quantity_cmp.py
   ├─ test_location_cmp.py
   ├─ test_grounding.py
   └─ test_pipeline_smoke.py
```

---

## 6. Data model (Pydantic, in `src/models.py`)

```python
from enum import Enum
from typing import Optional, Literal
from pydantic import BaseModel, Field

class Statement(BaseModel):
    id: str                      # "S1"
    speaker: str                 # fictional name or role
    role: str                    # "witness", "suspect", "officer", "security guard"
    date_given: Optional[str]    # when the statement was made
    text: str

class TimeValue(BaseModel):
    raw: str                                 # "around nine at night"
    start: Optional[str] = None              # ISO datetime, normalized
    end: Optional[str] = None                # window end (for ranges / vagueness)
    precision: Literal["exact","minute","hour","part_of_day","day","unknown"] = "unknown"
    relative_to: Optional[str] = None        # "after the alarm", resolved later if possible

class LocationValue(BaseModel):
    raw: str
    canonical: Optional[str] = None          # "harbor street warehouse"
    level: Literal["room","building","street","area","unknown"] = "unknown"

class QuantityValue(BaseModel):
    raw: str
    value: Optional[float] = None
    unit: Optional[str] = None               # "people", "cars", "usd"
    approximate: bool = False

class Fact(BaseModel):
    id: str                                  # "S1-F03"
    statement_id: str
    speaker: str
    subject: str                             # who/what the fact is about
    predicate: str                           # action or state: "left", "saw", "was parked"
    object: Optional[str] = None
    time: Optional[TimeValue] = None
    location: Optional[LocationValue] = None
    quantity: Optional[QuantityValue] = None
    attributes: dict[str, str] = {}          # {"vehicle_color": "red"}
    polarity: Literal["affirmed","negated"] = "affirmed"
    hedged: bool = False                     # "I think", "maybe", "around"
    quote: str                               # exact span from source
    char_start: int
    char_end: int
    extraction_confidence: float = Field(ge=0, le=1, default=0.8)

class ContradictionType(str, Enum):
    TIME = "time"
    LOCATION = "location"
    QUANTITY = "quantity"
    SEQUENCE = "sequence"
    ATTRIBUTE = "attribute"
    PRESENCE = "presence"        # was / was not there, did / did not do

class Contradiction(BaseModel):
    id: str
    type: ContradictionType
    fact_a: Fact
    fact_b: Fact
    rule_triggered: str                      # e.g. "time_window_no_overlap"
    normalized_a: str                        # human-readable normalized value
    normalized_b: str
    judge_verdict: Literal["inconsistent","compatible","uncertain"]
    judge_explanation: str                   # plain language, neutral tone
    possible_innocent_explanations: list[str] = []   # e.g. "different clocks", "estimate"
    confidence: float                        # 0..1
    severity: Literal["high","medium","low"]
    review_status: Literal["pending","confirmed","dismissed","follow_up"] = "pending"
    reviewer_note: str = ""
```

**Important:** `possible_innocent_explanations` is a signature feature. It reinforces "flag is not proof" and impresses judges.

---

## 7. Pipeline in detail

### Stage 1: Segmentation (`segment.py`)
- Split each statement into sentences while keeping `(start, end)` char offsets into the original text.
- Use a simple regex splitter or `nltk.punkt` (offline-safe fallback to regex).
- Output: `list[Sentence(idx, text, start, end)]`.

### Stage 2: Fact extraction (`extract.py`)
- One LLM call per statement (or per ~10 sentences).
- Input: speaker, role, numbered sentences. Output: strict JSON array matching `Fact` (minus ids/offsets).
- Temperature 0. Use JSON mode if provider supports it; otherwise "return only JSON" plus a repair step.
- **Grounding check (critical):**
  1. Verify `quote` is a substring of the statement text (case-insensitive, whitespace-normalized).
  2. Compute `char_start`/`char_end` from the match. If no match, try fuzzy match (`rapidfuzz.partial_ratio >= 92`); else **drop the fact** and log it.
- Resolve pronouns inside the prompt ("I" = the speaker's name).
- Mark `hedged=true` when the quote contains hedging cues.

### Stage 3: Normalization (`normalize.py`)
- **Time:** parse with `dateparser` using the statement's `date_given`/case date as the base. Map vague phrases to windows:
  - "around 9 PM" to 20:45-21:15 (precision `hour`, tolerance ±15 min)
  - "late evening" to 20:00-23:59 (precision `part_of_day`)
  - "just after midnight" to 00:00-00:30
- **Numbers:** words to digits ("three" to 3); "a couple" to 2 approximate; "a few" to 3-5 approximate; "dozens" to approximate lower bound.
- **Locations:** lowercase, strip articles, alias map per case (`"the warehouse" -> "harbor street warehouse"`), fuzzy canonicalization with `rapidfuzz`. Assign hierarchy level (room < building < street < area) so "the loading dock" inside "the warehouse" is **not** a conflict.
- **Entities:** canonicalize names/roles (`"Mr. Rao"`, `"Rao"`, `"the manager"` map via a per-case alias table; optionally LLM-assisted alias resolution).

### Stage 4: Candidate pairing (`candidates.py`)
Goal: avoid O(n²) LLM calls and avoid comparing unrelated facts.
- Only pair facts from **different statements** (optionally also same-speaker self-contradictions, as a stretch feature).
- A pair is a candidate if they share a **topic key**: same canonical subject entity AND similar predicate (rapidfuzz token ratio ≥ 70 on predicate+object, or shared event tag), OR same canonical location AND overlapping time window.
- Optional upgrade: embeddings for semantic similarity. Skip unless time allows.

### Stage 5: Rule-based comparators (`comparators/`)
Each comparator returns `None` (compatible / not applicable) or a `Hypothesis(type, rule, normalized_a, normalized_b, strength)`.

| Comparator | Logic | Conflict rule |
|---|---|---|
| time | Compare windows of facts about the same event | Windows do not overlap after tolerance, or gap > threshold |
| location | Same subject at overlapping times | Canonical locations differ at the same hierarchy level and are not parent/child |
| quantity | Same counted thing | Values differ beyond tolerance (exact: any diff; approximate: > 25% or outside range) |
| sequence | Ordered events (A before B) | Statement 1 orders A<B, statement 2 orders B<A |
| attribute | Same entity attribute (color, make, clothing) | Different values, not synonyms (use small synonym table) |
| presence | Same person/thing at same place/time | One affirms, other negates (`polarity` differs) |

Tolerances live in `config.py` (default time tolerance 15 min, quantity tolerance 25% for approximate values).

### Stage 6: LLM judge (`judge.py`)
- Input: both quotes (with surrounding sentence), normalized values, rule triggered.
- Output JSON: `verdict` (inconsistent / compatible / uncertain), `explanation` (neutral, one or two sentences), `possible_innocent_explanations` (up to 3), `severity_hint`.
- Purpose: filter false positives (paraphrase, different events, hierarchy, estimates) and produce human-readable reasons.
- Drop pairs the judge marks `compatible`. Keep `uncertain` as low-confidence flags.

### Stage 7: Scoring and ranking (`scoring.py`)

```
base      = {hard rule conflict: 0.70, soft/approximate conflict: 0.45}
+0.15 if judge verdict == "inconsistent"
-0.10 if judge verdict == "uncertain"
-0.10 for each hedged fact in the pair (max -0.20)
-0.10 if either fact's extraction_confidence < 0.6
+0.05 if the same conflict is independently found by 2 or more comparators
clamp to [0.05, 0.95]   # never 0 or 1: nothing is certain
```

- **Severity:** high if the contradicted fact is central (time/place of the key incident, or presence at the scene) and confidence ≥ 0.7; medium for 0.45-0.7; low otherwise.
- **Dedupe:** merge flags with the same unordered fact pair or near-identical quotes.
- **Rank:** severity, then confidence.

### Stage 8-9: Persist and export
- Save pipeline output as JSON per case run.
- Save reviewer decisions in SQLite keyed by contradiction id.
- Export Markdown/HTML report: case summary, flagged items, quotes, reviewer notes, standard disclaimer.

---

## 8. LLM client wrapper (`llm_client.py`)

Requirements:
- `chat_json(system, user, schema=None) -> dict`
- **Disk cache** keyed by `sha256(model + system + user)` (SQLite). Cache hit means no network call.
- Retry with exponential backoff on 429/5xx (3 tries).
- **JSON repair:** strip code fences; on parse failure, one automatic retry asking the model to fix its JSON; then fail gracefully.
- `OFFLINE_MODE=true`: read only from `data/golden/` or the cache; raise a clear error if missing.
- Log token usage and latency (for the "scalability" slide).

---

## 9. Prompts (store in `prompts/`)

### 9.1 `extract_facts.md` (system prompt)

```
You extract factual claims from a fictional witness statement for a consistency-review tool.

Rules:
1. Return ONLY a JSON array. No prose, no markdown fences.
2. Each item is one atomic factual claim (who did what, when, where, how many, what it looked like).
3. "quote" MUST be copied EXACTLY from the statement, character for character. Do not paraphrase the quote.
4. Resolve "I/me/my" to the speaker's name in "subject".
5. Extract only what is stated. Do not infer or add facts.
6. Set "hedged": true when the quote contains uncertainty ("I think", "maybe", "around", "about", "roughly", "not sure").
7. Set "polarity": "negated" for denials ("I did not go to...", "nobody was there").
8. Put raw time/location/quantity phrases in the raw fields; do not normalize.
9. "extraction_confidence" is 0-1: how clearly the quote supports the claim.

Schema per item:
{
  "subject": str, "predicate": str, "object": str|null,
  "time_raw": str|null, "location_raw": str|null, "quantity_raw": str|null,
  "attributes": {str: str}, "polarity": "affirmed"|"negated",
  "hedged": bool, "quote": str, "sentence_idx": int, "extraction_confidence": float
}
```

### 9.2 `judge_contradiction.md` (system prompt)

```
You assist a human reviewer comparing two statements about the same fictional case.
You do NOT decide guilt or truthfulness. You only assess whether two claims are logically inconsistent.

Given two quotes and the normalized values a rule engine compared, decide:
- "inconsistent": both claims cannot be true together as worded
- "compatible": they can both be true (estimates, different events, one inside the other, paraphrase)
- "uncertain": not enough information

Return ONLY JSON:
{
  "verdict": "inconsistent"|"compatible"|"uncertain",
  "explanation": "1-2 neutral sentences. Never accuse anyone of lying.",
  "possible_innocent_explanations": ["up to 3 short items"],
  "severity_hint": "high"|"medium"|"low"
}
```

---

## 10. Synthetic case dataset (`data/cases/harbor_street/case.json`)

Fictional case: **"Harbor Street Warehouse Break-in"**, 3 nights ago, fictional people only.

Statements (4):
- **S1, Maya Iyer (security guard):** says she did her last round at 9:00 PM, saw 2 people near the loading dock, one wearing a red jacket, left for home at 10:30 PM, and the side gate was locked.
- **S2, Daniel Rao (night-shift supervisor):** says he left at 9:15 PM, saw a single person near the dock in a dark jacket, and that Maya was still on site at 11 PM.
- **S3, Priya Nair (neighbor):** says she heard a loud noise around 10:45 PM, saw a blue van parked on Harbor Street, and saw the side gate open.
- **S4, Karan Mehta (delivery driver):** says he was at the warehouse from 8:30 to 9:30 PM, then drove straight to the depot, did not see anyone else, and his van is white.

### Planted contradictions (`ground_truth.json`): aim for 8-10

| ID | Type | Statements | Description |
|---|---|---|---|
| G1 | time | S1 vs S2 | Maya says she left at 10:30 PM; Daniel says she was still there at 11 PM |
| G2 | quantity | S1 vs S2 | 2 people near the dock vs 1 person |
| G3 | attribute | S1 vs S2 | red jacket vs dark jacket |
| G4 | attribute | S3 vs S1 | side gate open vs locked |
| G5 | time | S3 vs S1 | noise at 10:45 PM while Maya says she was gone at 10:30 (cross-checks presence) |
| G6 | attribute | S3 vs S4 | blue van vs white van |
| G7 | presence | S4 vs S2 | Karan says nobody else was there; Daniel/Maya report people at the dock |
| G8 | sequence | S2 vs S1 | Daniel leaves before the last round (S1 says round at 9:00 and Daniel was present after) |

Also plant **3 decoys (compatible pairs)** to test false-positive control:
- "around 9" vs "9:10 PM" (within tolerance)
- "the warehouse" vs "the loading dock" (parent/child location)
- "a few people" vs "3 people" (approximate vs exact)

You (or Codex) should write the full natural-language statements so that each planted item is actually present with realistic phrasing, including hedges and paraphrases.

---

## 11. Streamlit UI specification

Aesthetic goal: clean, professional, dark or neutral "case-file" look. Custom CSS in `app/components/styles.css`. Top banner: **FICTIONAL DATA - ANALYSIS AID, NOT EVIDENCE OF WRONGDOING**.

### Layout
Sidebar: case selector, "Run analysis" button, filters (type, severity, min confidence, review status), tolerance sliders (time minutes, quantity %), "Offline demo mode" toggle.

### Tabs
1. **Overview:** KPI cards (statements, facts extracted, flags by severity, reviewed %), a short case summary.
2. **Statements:** each statement as a card with the extracted facts highlighted inline in the text (color per fact type).
3. **Flags:** ranked list. Each row: type chip, severity badge, confidence meter, one-line summary.
4. **Compare (hero view):** pick a flag, see a two-column side-by-side. Left = Statement A excerpt, right = Statement B excerpt. Conflicting spans highlighted in matching colors. Below: normalized values, rule triggered, judge explanation, "Possible innocent explanations", and review buttons (Confirm / Dismiss / Needs follow-up + note).
5. **Timeline:** Plotly chart, one lane per speaker, events plotted at normalized times (windows as bars), conflicts shown as red connectors. This is the "wow" visual.
6. **Report:** preview and download (Markdown/HTML/JSON).
7. **Evaluation (judge-facing):** precision, recall, F1 against planted ground truth, plus a table of decoys correctly not flagged.

### UX details that win demos
- Loading state with stage-by-stage progress ("Extracting facts... Normalizing... Comparing...").
- Confidence shown as a bar plus label ("Possible inconsistency, needs review"), never as a "lie probability".
- Keyboard-friendly review: next/previous flag.
- Empty-state and error-state messages.

---

## 12. Evaluation (`src/evaluate.py`)

- Match predicted flags to ground-truth items by (statement pair + type + overlapping quotes/keywords).
- Report: **precision, recall, F1**, number of decoys flagged (false positives), extraction grounding rate (% of facts with verified quotes), average latency per case, and LLM calls (cached vs fresh).
- Include an ablation table for the PPT: *LLM-only baseline* vs *rules-only* vs *hybrid (ours)*. Even a rough version is a strong "technical implementation" signal.

---

## 13. Build workflow (24-hour plan)

Adjust to when you start. Target: **working end-to-end by hour 8**, polish after that.

| Hours | Phase | Deliverable |
|---|---|---|
| 0-1 | Setup | Repo, venv, deps, `.env.example`, folder skeleton, `AGENTS.md`, git init |
| 1-3 | Data + models | `models.py`, full synthetic case, ground truth, prompts |
| 3-6 | Extraction core | `llm_client.py` (cache/retry), `segment.py`, `extract.py` with grounding check; run on all 4 statements |
| 6-9 | Normalize + compare | `normalize.py`, comparators, `candidates.py`, tests for each comparator |
| 9-11 | Judge + scoring | `judge.py`, `scoring.py`, `pipeline.py` end-to-end CLI run |
| 11-15 | UI | Streamlit tabs: Statements, Flags, Compare (hero), Overview |
| 15-17 | Timeline + review + export | Plotly timeline, review persistence, report export |
| 17-19 | Evaluation | `evaluate.py`, metrics tab, ablation numbers |
| 19-21 | Polish | CSS, loading states, error handling, golden offline data, README |
| 21-23 | Submission | 7-slide PPT, demo video or script rehearsal, deploy link if possible, repo cleanup |
| 23-24 | Buffer | Final test on a clean clone, submit before the deadline |

**Cut line if behind schedule:** drop the timeline chart and self-contradictions first; never drop grounding, side-by-side view, or the "not proof" framing.

---

## 14. PPT mapping (mandatory 7 slides)

1. **Problem Statement:** inconsistent dates/places/quantities across statements cost investigators time and invite oversight errors. One striking example.
2. **Proposed Solution:** the pipeline diagram (section 3), simplified.
3. **Target Users:** investigators, legal-aid teams, compliance/HR reviewers.
4. **Technical Approach:** hybrid LLM + rules, grounding guard, normalization with tolerance windows, LLM judge, caching, metrics from section 12.
5. **Market & Business Potential:** legal-tech, law enforcement tooling, insurance claims, corporate investigations; SaaS per-case or per-seat pricing.
6. **Scalability & Future Scope:** more statements and long documents (chunking), embeddings for candidate search, multilingual statements, audio transcripts, integration with case-management tools, on-prem deployment for privacy.
7. **If We Had More Time:** self-contradiction detection, cross-document evidence linking, fine-tuned extraction model, richer entity resolution, audit trail and access control.

---

## 15. Demo script (about 3 minutes)

1. (15s) State the problem with one concrete contradiction.
2. (20s) Load the Harbor Street case, show the "fictional data, not proof" banner.
3. (20s) Click Analyze; show the progress stages.
4. (30s) Overview and Statements tab: facts highlighted in text.
5. (60s) **Compare view** on the top flag: side-by-side quotes, normalized values, judge explanation, innocent explanations; confirm one, dismiss one.
6. (20s) Timeline view showing conflicts visually.
7. (15s) Evaluation tab: precision/recall plus decoys correctly ignored.
8. (10s) Export report and close with impact and future scope.

Prepare a **fallback**: turn on Offline demo mode (cached results) and keep a screen recording as backup.

---

## 16. Risks and mitigations

| Risk | Mitigation |
|---|---|
| LLM hallucinated quotes | Grounding check; drop ungrounded facts |
| Too many false positives | Hierarchy-aware locations, tolerance windows, LLM judge filter, decoy tests |
| API rate limit or outage during demo | Disk cache, golden files, offline mode |
| Time-parsing errors | Unit tests with a table of phrases; explicit vague-phrase map |
| Scope creep | Follow the cut line in section 13 |
| Over-claiming | Neutral wording everywhere; disclaimer in UI and report |
| Secrets leaking to git | `.env` in `.gitignore`; only `.env.example` committed |

---

## 17. Handoff prompts

### 17.1 `AGENTS.md` for Codex CLI (put in repo root)

```markdown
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
```

### 17.2 Context prompt for a new chat (paste after this document)

```
I'm building a project for HackDay 2.0 (24-hour online hackathon, challenge FOR07 Contradiction Hunter).
The full architecture and context is in the document above. I'm working solo in VS Code and using
Codex CLI as my coding agent. I want to win with a polished, impressive demo.

Please act as my technical lead:
1. Keep answers short and give me ONE step at a time.
2. Never ask me for my .env file, API keys, or request headers.
3. Push back honestly if I'm over-scoping or a design choice is weak.
4. Help me review Codex's output, debug errors I paste, and prepare the 7-slide PPT and demo script.

Current status: [fill in the phase and what's done]
Next: [what I want to do]
```

### 17.3 Phase prompts for Codex CLI (run one at a time)

**Phase 0: Setup**
```
Read docs/ARCHITECTURE.md and AGENTS.md. Create the repository skeleton from section 5, with
requirements.txt (streamlit, pydantic>=2, openai, python-dotenv, dateparser, python-dateutil,
rapidfuzz, plotly, pandas, jinja2, pytest), a .gitignore that excludes .env, .cache, __pycache__,
and venv, and a .env.example from section 4. Add empty module files with docstrings. Do not
implement logic yet. Show me the tree when done.
```

**Phase 1: Models, config, data**
```
Implement src/config.py (env loading, tolerances) and src/models.py exactly per section 6.
Then create data/cases/harbor_street/case.json with 4 realistic fictional statements and
ground_truth.json with the 8 planted contradictions and 3 decoys from section 10. Each planted
item must be present in the statement text with natural phrasing, including some hedges.
Add a test that loads the case and validates it against the models.
```

**Phase 2: LLM client + extraction**
```
Implement src/llm_client.py per section 8 (OpenAI-compatible client, SQLite cache keyed by sha256,
retry/backoff, JSON repair, OFFLINE_MODE). Implement src/segment.py with offsets and src/extract.py
using prompts/extract_facts.md (create it from section 9.1). Implement the grounding check: exact
then fuzzy (rapidfuzz partial_ratio >= 92) quote matching, computing char_start/char_end, dropping
ungrounded facts with a log line. Write tests for grounding using fake LLM responses (no network).
Add a CLI to run extraction on the case and print facts per statement.
```

**Phase 3: Normalization + comparators**
```
Implement src/normalize.py (time windows with dateparser and the vague-phrase map, number words,
location canonicalization with hierarchy and per-case alias table, entity aliases) and the five
comparators plus presence in src/comparators/ per section 7. Implement src/candidates.py.
Write table-driven pytest tests for each comparator, including the three decoy pairs which must
NOT be flagged. Run pytest and fix failures.
```

**Phase 4: Judge, scoring, pipeline**
```
Implement prompts/judge_contradiction.md (section 9.2), src/judge.py, src/scoring.py (exact formula
in section 7 stage 7), and src/pipeline.py that runs all stages and writes results JSON to
outputs/. Add a CLI. Run it on the Harbor Street case and print a ranked table of flags with type,
severity, confidence and both quotes.
```

**Phase 5: Evaluation**
```
Implement src/evaluate.py per section 12: match predictions to ground truth, print precision,
recall, F1, decoy false positives, grounding rate, latency, and cached vs fresh LLM calls. Also add
baseline modes: llm_only (skip rule engine, ask the judge to compare all pairs) and rules_only
(skip judge) so I can produce an ablation table.
```

**Phase 6: Streamlit UI**
```
Build the Streamlit app per section 11: banner, sidebar controls, tabs Overview, Statements
(inline highlighted facts), Flags, Compare (side-by-side with highlighted spans, normalized values,
rule, judge explanation, innocent explanations, review buttons that persist via src/storage.py),
Timeline (Plotly), Report, Evaluation. Use custom CSS in app/components/styles.css for a polished
look. Add progress stages while the pipeline runs and a clear offline-demo toggle. Keep the
logic in src/, with the app only calling pipeline functions.
```

**Phase 7: Report + polish + golden data**
```
Implement src/report.py (Markdown/HTML export with the not-proof disclaimer) and a script that
saves golden extraction outputs to data/golden/ so OFFLINE_MODE works. Write README.md with setup,
run, and architecture summary. Run the full test suite and a clean-run checklist.
```

---

## 18. Definition of done (checklist)

- [ ] Pipeline runs end-to-end on the Harbor Street case from the CLI and the UI
- [ ] Every shown fact has a verified source quote
- [ ] At least 6 of 8 planted contradictions found; 0 of 3 decoys flagged
- [ ] Side-by-side view highlights both conflicting spans
- [ ] Every flag shows rule, normalized values, explanation, innocent explanations
- [ ] Review decisions persist; report export works
- [ ] "Fictional data / not proof" wording visible throughout
- [ ] Offline demo mode works with no network
- [ ] Tests pass; no secrets in git history
- [ ] README, 7-slide PPT, demo recording or script ready
- [ ] Submitted using the official form before the deadline (watch the DECODEP WhatsApp channel for links and timing)
