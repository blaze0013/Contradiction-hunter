# Build verification

Completed Phases 0–7 in section 17.3. Each phase was checked before the next began.

- Python 3.12 virtual environment installed from `requirements.txt`.
- Models validate four fictional statements, eight planted items and three decoys.
- Every accepted fact is an exact substring with verified character offsets.
- Offline extraction produces 25 grounded facts without network access.
- Offline pipeline produces eight ranked possible inconsistencies.
- Tests cover all six comparators and the three compatible decoys.
- Malformed JSON, bounded retry, cache and missing-golden paths are tested.
- A temporary empty cache plus a forbidden network stub verifies the offline path.
- Streamlit application tests run analysis, persist a follow-up decision, and navigate.
- Report escaping and review-note persistence are tested.
- Markdown, HTML and JSON reports were generated under `outputs/report/`.
- Full suite: **59 tests passed**.
- Final fixture evaluation: **precision 1.00, recall 1.00, F1 1.00; decoy false positives 0/3;
  grounding 25/25**.

All offline ablation modes replay authored extraction fixtures. Hybrid and LLM-only
also replay authored judge annotations. These metrics establish regression behavior,
not measured model quality. Live API testing and live-model ablation remain unmeasured.

No credential files were opened and no credentials were printed. Git was initialized without making
a commit. Generated caches, outputs and virtual environments are ignored.

The optional deployment, presentation file and submission actions are not part of
the requested Phase 0–7 build prompts. A demo script is included.
