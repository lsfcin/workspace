from _typeshed import Incomplete
from pathlib import Path

MIN_LINES: int
MIN_BYTES: int
HARD_CAP_BYTES: int
MAX_OUTLINE: int
FLAT_SPAN: int
HEADING_RE: Incomplete
FENCE_RE: Incomplete
PAGE_RE: Incomplete
ITEM_RE: Incomplete
LINK_RE: Incomplete

def needs_lod(lines: int, size: int) -> bool: ...
def build_lod(target: Path, text: str | None = None) -> str: ...
def write_lod_file(target: Path, text: str | None = None) -> Path: ...
