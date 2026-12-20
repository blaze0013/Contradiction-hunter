"""Offline sentence segmentation with exact source offsets."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Sentence:
    idx: int
    text: str
    start: int
    end: int


def segment(text: str) -> list[Sentence]:
    """Split on sentence boundaries, retaining original character positions."""
    result = []
    for match in re.finditer(r"\S.*?(?:[.!?](?=\s|$)|$)", text, re.DOTALL):
        result.append(Sentence(len(result), match.group(), match.start(), match.end()))
    return result
