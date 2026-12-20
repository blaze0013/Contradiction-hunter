"""SQLite persistence for reviewer decisions, separate from LLM caching."""
import sqlite3
from pathlib import Path
from typing import Literal
from pydantic import BaseModel
from src.config import ROOT
from src.models import RunResult

REVIEW_PATH = ROOT / ".cache/reviews.sqlite"


class Review(BaseModel):
    status: Literal["pending", "confirmed", "dismissed", "follow_up"]
    note: str = ""


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS reviews (case_id TEXT, flag_id TEXT, status TEXT, note TEXT, PRIMARY KEY(case_id, flag_id))")
    return db


def save_review(case_id: str, flag_id: str, review: Review, path: Path = REVIEW_PATH) -> None:
    """Persist a validated review decision; confirmation is not a finding of wrongdoing."""
    with _connect(path) as db:
        db.execute("INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?)", (case_id, flag_id, review.status, review.note))


def apply_reviews(result: RunResult, path: Path = REVIEW_PATH) -> RunResult:
    """Return a copy with saved reviewer states, preserving pipeline predictions."""
    with _connect(path) as db:
        rows = db.execute("SELECT flag_id, status, note FROM reviews WHERE case_id=?", (result.case.id,)).fetchall()
    saved = {identifier: Review(status=status, note=note) for identifier, status, note in rows}
    updated = result.model_copy(deep=True)
    for flag in updated.flags:
        if flag.id in saved:
            flag.review_status = saved[flag.id].status
            flag.reviewer_note = saved[flag.id].note
    return updated


def reset_reviews(case_id: str, path: Path = REVIEW_PATH) -> None:
    """Reset one case's review statuses to pending without erasing notes or other cases."""
    with _connect(path) as db:
        db.execute("UPDATE reviews SET status='pending' WHERE case_id=?", (case_id,))
