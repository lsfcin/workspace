# turn.py — UserPromptSubmit: stamp each prompt for the write and spend approval gates
import json, os, pathlib, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from feature_law import is_enabled  # noqa: E402
from platform_law import session_state  # noqa: E402


def main() -> None:
    write = is_enabled("write-approval")
    spend = is_enabled("spend-approval")
    if not (write or spend):
        return
    try:
        raw = os.environ.get("CLAUDE_TOOL_INPUT") or sys.stdin.read() or "{}"
        sid = json.loads(raw).get("session_id", "")
    except json.JSONDecodeError:
        return
    if sid:
        session_state(f"turn_{sid}").write_text(str(time.time_ns()), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
