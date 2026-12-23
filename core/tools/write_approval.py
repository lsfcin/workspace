# write_approval.py — no write token loads until Lucas approved the exact plan it carries out
"""Print a one-time CODE and exit 75 so Lucas can answer before the command loads a write token.
Design and the 2026-11-25 decisions: outputs/remote-edit-gate-plan.md."""
import atexit, hashlib, json, pathlib, secrets, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'hooks'))
from feature_law import is_enabled  # noqa: E402
from platform_law import secure_file, session_state  # noqa: E402
import turn_approval  # noqa: E402
from turn_approval import take_code as take_code  # noqa: E402

AWAITING = 75          # EX_TEMPFAIL: the plan is printed and waits for Lucas
TTL_S = 15 * 60        # a plan older than this is refused: long enough to read, short enough to rot
SHOWN = 75             # diff lines a plan prints; the rest is saved where the plan names it


_code = ""
_gated = False      # some verb in this process called gate()
_approved = ""      # the digest gate() verified
_consumed = False   # gauth already unlinked the plan for this process


@atexit.register
def _warn_unused() -> None:
    if _code and not _gated:
        print(f"WRITE APPROVAL: --approve {_code} reached a command that writes nothing; it was ignored.",
              file=sys.stderr)


def capture(argv: list[str] | None = None) -> str:
    """Capture the code before argparse, preserving it for later calls in the same CLI."""
    global _code
    code = turn_approval.take_code(argv)
    if code or argv is not None:
        _code = code
    return _code


def pending_path() -> pathlib.Path:
    """One plan at a time: a new plan replaces the old one (Lucas, 2026-11-25)."""
    return session_state("pending_write.json")


def digest(action: str, target: str, revision, payload) -> str:
    blob = json.dumps([action, target, revision, payload], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def request_lines(requests: list) -> list:
    """A batchUpdate shown as one compact JSON line per request: no renderer per request type to rot."""
    return [f"{i}. {json.dumps(r, ensure_ascii=False, separators=(',', ':'))}" for i, r in enumerate(requests, 1)]


def diff_lines(old: str, new: str, name: str) -> list:
    """Show counts and the first SHOWN lines, saving the full diff for review."""
    import difflib
    diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), "atual", "novo", lineterm=""))
    if not diff:
        return []
    full = session_state("pending_write.diff")
    full.write_text("\n".join(diff) + "\n", encoding="utf-8", newline="\n")
    body = diff[2:]
    plus = sum(1 for d in body if d.startswith("+"))
    minus = sum(1 for d in body if d.startswith("-"))
    shown = [f"{name}: +{plus} / -{minus} linhas"] + body[:SHOWN]
    return shown + ([f"… {len(body) - SHOWN} linhas a mais — diff completo em {full}"] if len(body) > SHOWN else [])


def _refuse(why: str) -> None:
    sys.exit(f"WRITE APPROVAL REFUSED: {why}\n    Nothing was written. Run the command again WITHOUT --approve for a fresh plan.")


def gate(action: str, target: str, payload, lines: list, revision="") -> None:
    """Call BEFORE loading a write token. No CODE: print the plan and exit 75. CODE: verify or refuse."""
    global _gated, _approved
    capture()
    _gated = True
    if not is_enabled("write-approval"):
        return
    want = digest(action, target, revision, payload)
    path = pending_path()
    if not _code:
        code = secrets.token_hex(3)
        sid, turn, _ = turn_approval.identity()
        path.write_text(json.dumps({"code": code, "digest": want, "created": time.time(), "turn": turn, "sid": sid,
                                    "action": action, "target": target}), encoding="utf-8", newline="\n")
        secure_file(path)
        print(f"WRITE PLAN — {action} {target}")
        print("\n".join(f"    {line}" for line in lines) or "    (no change)")
        print(f"\n[PLAN READY — AWAITING LUCAS] CODE {code}. Stop here: show this plan to Lucas and end your turn."
              f"\n    Only after he answers, rerun the same command with --approve {code}.")
        sys.exit(AWAITING)
    try:
        plan = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        plan = {}
    if not isinstance(plan, dict) or plan.get("code") != _code:
        _refuse(f"no pending plan has CODE {_code}.")
    created = plan.get("created")
    if type(created) not in (int, float) or not time.time() - TTL_S <= created < float("inf"):
        _refuse(f"the plan is older than {TTL_S // 60} min.")
    if plan.get("digest") != want:
        _refuse("the plan changed since it was shown — the remote document moved, or the payload differs.")
    if reason := turn_approval.unanswered(plan, _code):
        _refuse(reason)
    _approved = want


def consent() -> None:
    """Let `auth --write` renew a write token without a write plan."""
    global _consumed
    capture()
    _consumed = True


def consume(grant: str) -> None:
    """gauth.auth(write=True) calls this, so a verb that forgot gate() is refused, never left unguarded.
    The first write unlinks the approved plan; later writes in the same process reuse that approval."""
    global _consumed
    if _consumed or not is_enabled("write-approval"):
        return
    path = pending_path()
    try:
        plan = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        plan = {}
    if not isinstance(plan, dict) or not _approved or plan.get("digest") != _approved or plan.get("code") != _code:
        raise PermissionError(f"WRITE APPROVAL: no approved plan for a '{grant}' write in this process — "
                              "the verb must call write_approval.gate() before loading its write token.")
    path.unlink()
    _consumed = True
