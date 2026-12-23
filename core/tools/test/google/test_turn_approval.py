# test_turn_approval.py — regression tests for D1_critic findings in turn_approval.py and write_approval.py
import json, pathlib, sys
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import turn_approval as ta  # noqa: E402
import write_approval as wa  # noqa: E402


def _write_claude(tmp_path, sid, rows, subdir="proj"):
    p = tmp_path / "projects" / subdir / f"{sid}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8", newline="\n")
    return p


def test_claude_remove_without_content_preserves_queued_ts(tmp_path, monkeypatch):
    sid = "sess-remove"
    _write_claude(tmp_path, sid, [
        {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-12-22T10:00:00Z", "content": "ok"},
        {"type": "queue-operation", "operation": "remove", "timestamp": "2026-12-22T10:00:01Z"},
        {"type": "queue-operation", "operation": "dequeue", "timestamp": "2026-12-22T10:00:20Z"},
        {"type": "user", "origin": {"kind": "human"}, "promptId": "p2", "timestamp": "2026-12-22T10:00:21Z",
         "message": {"content": "ok"}},
    ])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "claude"), (1, "systemd")])
    _, turn, ts = ta.identity()
    assert turn == "p2"
    assert ts == ta._parse_iso("2026-12-22T10:00:00Z")


def test_claude_block_list_content_matches_enqueue_ts(tmp_path, monkeypatch):
    sid = "sess-blocks"
    _write_claude(tmp_path, sid, [
        {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-12-22T10:00:00Z", "content": "go"},
        {"type": "queue-operation", "operation": "dequeue", "timestamp": "2026-12-22T10:00:30Z"},
        {"type": "user", "origin": {"kind": "human"}, "promptId": "p3", "timestamp": "2026-12-22T10:00:31Z",
         "message": {"content": [{"type": "text", "text": "go"}]}},
    ])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "claude"), (1, "systemd")])
    _, turn, ts = ta.identity()
    assert turn == "p3"
    assert ts == ta._parse_iso("2026-12-22T10:00:00Z")


def test_claude_missing_prompt_id_fails_closed_not_prior_turn(tmp_path, monkeypatch):
    sid = "sess-nopid"
    _write_claude(tmp_path, sid, [
        {"type": "user", "origin": {"kind": "human"}, "promptId": "p1", "timestamp": "2026-12-22T10:00:00Z",
         "message": {"content": "first"}},
        {"type": "user", "origin": {"kind": "human"}, "timestamp": "2026-12-22T10:05:00Z",
         "message": {"content": "second without promptId"}},
    ])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "claude"), (1, "systemd")])
    msg = ta.unanswered({"sid": sid, "turn": "p0", "created": 1.0}, "abc123")
    assert "turn_approval.py" in msg and "claude" in msg


def test_claude_symlinked_project_dir_and_collision(tmp_path, monkeypatch):
    sid = "sess-sym"
    real = tmp_path / "real_proj"
    real.mkdir()
    (real / f"{sid}.jsonl").write_text(json.dumps({
        "type": "user", "origin": {"kind": "human"}, "promptId": "p9", "timestamp": "2026-12-22T10:00:00Z",
        "message": {"content": "hi"},
    }) + "\n", encoding="utf-8", newline="\n")
    (tmp_path / "projects").mkdir()
    (tmp_path / "projects" / "linked").symlink_to(real)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "claude"), (1, "systemd")])
    assert ta.identity()[1] == "p9"
    _write_claude(tmp_path, sid, [{"type": "user", "origin": {"kind": "human"}, "promptId": "p10",
                                   "timestamp": "2026-12-22T10:01:00Z", "message": {"content": "hi"}}], subdir="dup")
    assert "ambiguous" in ta.unanswered({"sid": sid, "turn": "p0", "created": 1.0}, "abc123")


def test_unanswered_rejects_non_positive_created(tmp_path, monkeypatch):
    sid = "sess-pos"
    _write_claude(tmp_path, sid, [
        {"type": "user", "origin": {"kind": "human"}, "promptId": "p2", "timestamp": "2026-12-22T10:00:00Z",
         "message": {"content": "hi"}},
    ])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", sid)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "claude"), (1, "systemd")])
    assert ta.unanswered({"sid": sid, "turn": "p1", "created": 0}, "abc123")
    assert ta.unanswered({"sid": sid, "turn": "p1", "created": -5.0}, "abc123")


def test_write_approval_corrupt_pending_json_refuses_cleanly(tmp_path, monkeypatch):
    pending = tmp_path / "pending_write.json"
    pending.write_text("{corrupt", encoding="utf-8", newline="\n")
    monkeypatch.setattr(wa, "pending_path", lambda: pending)
    monkeypatch.setattr(wa, "is_enabled", lambda _: True)
    monkeypatch.setattr(wa, "_code", "abc123")
    monkeypatch.setattr(wa, "_approved", "")
    with pytest.raises(SystemExit, match="WRITE APPROVAL REFUSED"):
        wa.gate("act", "tgt", "rev", "pay", ["line"])
