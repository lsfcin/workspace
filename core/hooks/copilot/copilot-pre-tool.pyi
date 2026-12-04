from _typeshed import Incomplete
from pathlib import Path
from typing import Any

def emit_allow(message: str = '', modified_args: dict[str, Any] | None = None) -> None: ...

DISPATCH: Incomplete
COMPACT: Incomplete

def gate(payload: dict[str, Any], tool: str, root: Path, messages: list[str], rewritten_reads: list[str] | None = None) -> bool: ...
def main() -> int: ...
