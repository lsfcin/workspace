# T1 write approval: no write token loads unless Lucas approved, in a later turn, the exact plan it carries out.
import json
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest
pytest.importorskip("googleapiclient"); pytest.importorskip("google_auth_oauthlib")  # google libs; skip loudly when absent (house: test_pptx.py)
import gauth
import sheets_core
import turn_approval as ta
import write_approval as wa
from conftest import WORKSPACE_ROOT


@pytest.fixture
def proof_state(tmp_path, monkeypatch):
    monkeypatch.setenv("WOS_SESSION_STATE", str(tmp_path))
    for key in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_ROOT_CONVERSATION_ID",
                "ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "python3"), (1, "systemd")])
    return tmp_path


@pytest.fixture
def plan_state(proof_state, monkeypatch):
    monkeypatch.setenv("CODEX_THREAD_ID", "s1")
    monkeypatch.setattr(wa, "time", SimpleNamespace(time=lambda: 2.0))
    (proof_state / "turn_s1").write_text("1000000000", encoding="utf-8", newline="\n")
    for name, value in (("_code", ""), ("_gated", False), ("_approved", ""), ("_consumed", False)):
        monkeypatch.setattr(wa, name, value)
    return proof_state


def plan(state, capsys):
    """Step 1: run the gate without CODE and return the CODE it printed."""
    with pytest.raises(SystemExit) as stop:
        wa.gate("sheets set", "id A1", [["x"]], ["Notas!A1: '' → 'x'"], revision=[])
    assert stop.value.code == wa.AWAITING
    assert "AWAITING LUCAS" in capsys.readouterr().out
    saved = json.loads((state / "pending_write.json").read_text(encoding="utf-8"))
    assert (saved["sid"], saved["turn"], saved["created"]) == ("s1", "1000000000", 2.0)
    return saved["code"]


def approve(state, monkeypatch, code, turn="3000000000"):
    (state / "turn_s1").write_text(turn, encoding="utf-8", newline="\n")
    monkeypatch.setattr(sys, "argv", ["cli", "--approve", code])


@pytest.mark.parametrize("argv", [["x", "--approve", "abc123", "y"], ["x", "--approve=abc123", "y"]])
def test_the_code_leaves_argv_before_any_parser_sees_it(argv):
    assert wa.take_code(argv) == "abc123" and argv == ["x", "y"]


def test_a_plan_approved_in_a_later_turn_unlocks_one_process_and_is_spent(plan_state, monkeypatch, capsys):
    approve(plan_state, monkeypatch, plan(plan_state, capsys))
    wa.gate("sheets set", "id A1", [["x"]], [], revision=[])
    wa.consume("sheets")
    wa.consume("sheets")  # a second write in the same process reuses the approval
    assert not (plan_state / "pending_write.json").exists()


@pytest.mark.parametrize("why,change", [
    ("same turn", lambda s, m, c: approve(s, m, c, turn="1000000000")),
    ("wrong code", lambda s, m, c: approve(s, m, "000000")),
    ("expired", lambda s, m, c: (approve(s, m, c), m.setattr(wa, "TTL_S", -1))),
])
def test_an_approval_lucas_did_not_give_is_refused(plan_state, monkeypatch, capsys, why, change):
    change(plan_state, monkeypatch, plan(plan_state, capsys))
    with pytest.raises(SystemExit, match="REFUSED"):
        wa.gate("sheets set", "id A1", [["x"]], [], revision=[])
    assert not wa._approved, why


def test_a_document_that_moved_since_the_plan_is_refused(plan_state, monkeypatch, capsys):
    approve(plan_state, monkeypatch, plan(plan_state, capsys))
    with pytest.raises(SystemExit, match="changed since"):
        wa.gate("sheets set", "id A1", [["x"]], [], revision=[["someone typed here"]])


@pytest.mark.parametrize("grant", sorted(g for g, row in gauth.grants().items() if row[1]))
def test_a_write_token_without_a_gate_is_refused_before_it_loads(plan_state, grant):
    """Every write grant grants.txt declares, a new one included: no allowlist to forget to grow."""
    with pytest.raises(PermissionError, match="write_approval.gate"):
        gauth.auth("personal", grant, write=True)


def test_consenting_to_a_write_token_needs_no_plan(plan_state, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["cli", "--approve=ABC"])
    wa.consent()  # gcli.auth_command, for an `auth --write`: a dead write token must stay renewable
    assert sys.argv == ["cli"] and wa._code == "ABC"
    wa.consume("drive")


def gdrive(monkeypatch, names: dict):
    """The gdrive CLI with Drive's file metadata faked: no network, no token."""
    from importlib.machinery import SourceFileLoader
    from importlib.util import module_from_spec, spec_from_loader
    loader = SourceFileLoader("gdrive_cli", str(WORKSPACE_ROOT / "core/tools/files/gdrive"))
    cli = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(cli)
    monkeypatch.setattr(gauth, "resolve_alias", lambda a: "personal")
    monkeypatch.setattr(cli, "_meta", lambda alias, fid: {"id": fid, "name": names[fid], "modifiedTime": "t0"})
    return cli


def test_trashing_many_files_is_one_plan_that_names_each_of_them(plan_state, monkeypatch, capsys):
    cli = gdrive(monkeypatch, {"a1": "Ata.pdf", "b2": "Notas"})
    with pytest.raises(SystemExit) as stop:
        cli.cmd_rm(None, ["a1", "b2"])
    out = capsys.readouterr().out
    assert stop.value.code == wa.AWAITING and out.count("CODE") == 1
    assert "'Ata.pdf' (a1)" in out and "'Notas' (b2)" in out


def test_a_local_file_edited_after_its_upload_plan_is_refused(plan_state, monkeypatch, capsys, tmp_path):
    cli = gdrive(monkeypatch, {})
    doc = tmp_path / "aula.md"
    doc.write_text("v1", encoding="utf-8", newline="\n")
    with pytest.raises(SystemExit):
        cli.cmd_put(None, str(doc), "root", None, None)
    code = json.loads((plan_state / "pending_write.json").read_text(encoding="utf-8"))["code"]
    doc.write_text("v2", encoding="utf-8", newline="\n")
    approve(plan_state, monkeypatch, code)
    with pytest.raises(SystemExit, match="changed since"):
        cli.cmd_put(None, str(doc), "root", None, None)


def test_a_body_replace_shows_its_diff_capped_and_saves_all_of_it(plan_state):
    old = "\n".join(f"linha {i}" for i in range(200))
    new = old.replace("linha 150", "linha cento e cinquenta")
    assert wa.diff_lines(old, old, "doc.md") == []
    lines = wa.diff_lines("", new, "doc.md")
    assert lines[0] == "doc.md: +200 / -0 linhas" and len(lines) == 1 + wa.SHOWN + 1
    assert str(plan_state / "pending_write.diff") in lines[-1]
    assert "+linha cento e cinquenta" in (plan_state / "pending_write.diff").read_text(encoding="utf-8")


def test_the_plan_names_only_the_cells_that_change():
    old = {"range": "'Aba 2'!B2:C3", "values": [["1", "2"], ["3"]]}
    assert sheets_core.cell_lines(old, [["1", "9"], ["3", "4"]]) == ["Aba 2!C2: '2' → '9'", "Aba 2!C3: '' → '4'"]


def test_import_preserves_argv():
    script = "import sys; before = sys.argv[:]; import write_approval; assert sys.argv == before"
    subprocess.run([sys.executable, "-c", script, "--approve", "ABC"], cwd=WORKSPACE_ROOT / "core/tools", check=True)


def test_gauth_captures_before_main(plan_state, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["cli", "--approve", "ABC", "write"])
    seen = []
    gauth.run(lambda: seen.append((wa._code, sys.argv[1:])))
    assert seen == [("ABC", ["write"])]


def jsonl(path, *entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(map(json.dumps, entries)) + "\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize("operations, stamp", [("dequeue", 2.), ("remove", 5.), ("", 2.), ("dequeue remove", 2.)])
def test_claude_uses_human_delivery_and_queue_time(proof_state, monkeypatch, operations, stamp):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(proof_state))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    user = {"type": "user", "origin": {"kind": "human"}, "promptId": "p2",
            "timestamp": "1970-01-01T00:00:05Z", "message": {"role": "user", "content": "yes"}}
    enq = {"type": "queue-operation", "operation": "enqueue", "content": "yes", "timestamp": "1970-01-01T00:00:02Z"}
    queue = [enq, *({**enq, "operation": op, "content": None if op == "dequeue" else enq["content"]} for op in operations.split())]
    if not operations:
        queue += [enq, {**user, "promptId": "p1"}]
    ignored = [{"origin": {"kind": "task-notification"}}, {"type": "attachment"}, {"origin": None}, {"isMeta": True}]
    jsonl(proof_state / "projects/project/s1.jsonl", *queue, user,
          *({**user, "promptId": "ignored", **fields} for fields in ignored))
    assert ta.identity() == ("s1", "p2", stamp)
    result = ta.unanswered({"sid": "s1", "turn": "p1", "created": 3}, "ABC")
    assert result == "" if stamp == 5. else "after the plan was created" in result


def test_agy_uses_root_and_last_explicit_turn(proof_state, monkeypatch):
    monkeypatch.setenv("ANTIGRAVITY_APP_DATA_DIR", str(proof_state))
    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", "leaf")
    monkeypatch.setenv("ANTIGRAVITY_ROOT_CONVERSATION_ID", "root")
    path = proof_state / "brain/root/.system_generated/logs/transcript.jsonl"
    user = {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 2, "created_at": "1970-01-01T00:00:05Z"}
    system = [{**user, "type": "SYSTEM_MESSAGE", "source": source} for source in ("SYSTEM_SDK", "SYSTEM")]
    plan = {"sid": "root", "turn": "1", "created": 3}
    jsonl(path, {**user, "step_index": 1}, user, *system)
    assert ta.identity() == ("root", "2", 5.) and ta.unanswered(plan) == ""
    for entries in (system, [user, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}]):
        jsonl(path, *entries)
        assert ta.identity() == ("", "", 0.)
        assert "turn_approval.py: agy transcript/turn proof unavailable" in ta.unanswered(plan)
    jsonl(path, user)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "other")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(proof_state))
    monkeypatch.setattr(ta, "_ancestors", lambda: [(3, "python3"), (2, "claude"), (1, "agy")])
    assert "turn_approval.py: claude transcript/turn proof unavailable" in ta.unanswered(plan)


def test_codex_proof_is_bound_to_session_turn_and_plan_time(plan_state):
    plan = {"sid": "s1", "turn": "previous", "created": 0.5}
    assert ta.identity() == ("s1", "1000000000", 1.) and ta.unanswered(plan) == ""
    assert "same turn" in ta.unanswered({**plan, "turn": "1000000000"})
    for sid in ("another-session", ""):
        assert "session" in ta.unanswered({**plan, "sid": sid})
    for created in (1., "0.5", None, False, float("nan")):
        assert "after the plan" in ta.unanswered({**plan, "created": created})
    (plan_state / "turn_s1").write_text("0", encoding="utf-8", newline="\n")
    assert "turn_approval.py: codex transcript/turn proof unavailable" in ta.unanswered(plan, "ABC")


@pytest.mark.parametrize("init, stdin, stdout, code, expected", [
    ("codex", True, True, "ABC", "codex transcript/turn proof unavailable"),
    ("bwrap", True, True, "ABC", "sandbox"),
    ("systemd", False, True, "ABC", "human terminal"),
    ("systemd", True, False, "ABC", "human terminal"),
    ("systemd", True, True, "", "human terminal"),
    ("systemd", True, True, "ABC", ""),
])
def test_human_terminal_and_pid_one(proof_state, monkeypatch, init, stdin, stdout, code, expected):
    for stream, tty in ((sys.stdin, stdin), (sys.stdout, stdout)):
        monkeypatch.setattr(stream, "isatty", lambda tty=tty: tty)
    monkeypatch.setattr(ta, "_ancestors", lambda: [(2, "python3"), (1, init)])
    result = ta.unanswered({}, code)
    assert expected in result if expected else result == ""


def test_proc_walk_includes_init(tmp_path, monkeypatch):
    monkeypatch.setattr(ta, "_PROC", tmp_path)
    monkeypatch.setattr(ta, "os", SimpleNamespace(getpid=lambda: 2))
    for pid, name, parent in [(2, "python3", 1), (1, "codex", 0)]:
        path = tmp_path / str(pid) / "status"
        path.parent.mkdir()
        path.write_text(f"Name:\t{name}\nPPid:\t{parent}\n", encoding="utf-8", newline="\n")
    assert ta._ancestors() == [(2, "python3"), (1, "codex")]


@pytest.mark.parametrize("enabled", ["write-approval", "spend-approval", ""])
def test_turn_hook_checks_both_features(proof_state, monkeypatch, enabled):
    import feature_law
    seen = []
    monkeypatch.setattr(feature_law, "is_enabled", lambda name: seen.append(name) or name == enabled)
    monkeypatch.setenv("CLAUDE_TOOL_INPUT", '{"session_id": "s1"}')
    runpy.run_path(str(WORKSPACE_ROOT / "core/hooks/session/turn.py"), run_name="__main__")
    assert seen == ["write-approval", "spend-approval"]
    assert (proof_state / "turn_s1").exists() == bool(enabled)
