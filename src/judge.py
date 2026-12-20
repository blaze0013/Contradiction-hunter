"""Validated LLM review of deterministic proposals and all-pairs baseline."""
import json
from src.config import ROOT
from src.models import Case, Fact, Hypothesis, JudgeResponse, PairAssessment
from src.llm_client import LLMClient


def _compact_normalized(fact: Fact) -> dict:
    return fact.model_dump(
        mode="json",
        include={"subject", "predicate", "object", "time", "location", "quantity", "polarity", "hedged"},
        exclude_none=True,
    )


def judge_request(a: Fact, b: Fact, case: Case, hypothesis: Hypothesis | None) -> tuple[str, str]:
    """Supply only the two quotes, normalized values, and rule name."""
    system = (ROOT / "prompts/judge_contradiction.md").read_text(encoding="utf-8")
    payload = {
        "quote_a": a.quote,
        "quote_b": b.quote,
        "normalized_a": hypothesis.normalized_a if hypothesis else _compact_normalized(a),
        "normalized_b": hypothesis.normalized_b if hypothesis else _compact_normalized(b),
        "rule": hypothesis.rule if hypothesis else None,
    }
    user = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return system, user


def judge_pair(a: Fact, b: Fact, case: Case, hypothesis: Hypothesis | None, client: LLMClient) -> JudgeResponse | PairAssessment:
    """Validate the judge response via the sole LLM gateway."""
    system, user = judge_request(a, b, case, hypothesis)
    return client.chat_json(system, user, JudgeResponse if hypothesis else PairAssessment, max_tokens=600)
