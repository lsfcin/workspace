from _typeshed import Incomplete
from pathlib import Path

DISPATCH: Incomplete
PRE_READ: str
MD_GATE: str
CTX_GATE: str
TRACKER: str
PRUNE: str

def test_three_level_python_flow_footer_and_telemetry(tmp_path: Path) -> None: ...
def test_python_absent_and_stale_stubs_use_ast_without_touching_repo(tmp_path: Path) -> None: ...
def test_post_tool_tracker_skips_rewritten_specs_until_full_read(tmp_path: Path) -> None: ...
def test_dispatch_records_found_on_rewrite_and_prune_cleans_lod(tmp_path: Path, monkeypatch) -> None: ...
