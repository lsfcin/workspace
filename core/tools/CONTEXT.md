# Tools
> CLI tools callable via bash, one directory per family; routing block auto-synced on save.

Directory = feature, file = provider (`mail/gmail`). Rules & auth protocol: [`SPECS.md`](SPECS.md).
Run: `core/run tools/<family>/<provider> <args>` (e.g. `core/run tools/files/gdrive search --account personal "aula"`).

<!-- routing:start -->
## Routing

| Subdirectory | Description |
|--------------|-------------|
| [`assets/`](assets/CONTEXT.md) | Interface stubs for non-code assets (.imgif / .csvif), one file or a whole paper. |
| [`audio/`](audio/CONTEXT.md) | Speech to text. Backend leaf: `faster-whisper large-v3-turbo`, local, no network. |
| [`calendar/`](calendar/CONTEXT.md) | Read what is scheduled. Provider leaf: `gcalendar`. Auth: [`../auth/gauth.py`](calendar/../auth/gauth.py). |
| [`chat/`](chat/CONTEXT.md) | Exported conversation to navigable text — voice notes transcribed inline, bot noise dropped, secrets redacted. Provider leaf: `wazip` (WhatsApp). |
| [`delegate/`](delegate/CONTEXT.md) | Hand a task to another vendor's model through one contract: `return: answer` reads, `return: artifact` writes in an isolated copy held to checks. Leaf: `ask`; routes from `core/workers.txt`. |
| [`disk/`](disk/CONTEXT.md) | Where the disk went, and the safe half of getting it back. Provider leaf: `ubuntu` (apt, snap, flatpak). |
| [`docs/`](docs/CONTEXT.md) | Long-form documents, read and edited in place. Provider leaves: `gdocs` (Google Docs API), `docx` (local .docx form tables). |
| [`files/`](files/CONTEXT.md) | Remote file storage: list, search, download, upload. Provider leaves: `gdrive`, `onedrive` (rclone). |
| [`forms/`](forms/CONTEXT.md) | Surveys and their answers: a form written as a versioned spec, applied in one call. Provider leaf: `gforms`. |
| [`links/`](links/CONTEXT.md) | A link gets a name a room can be told out loud. Provider leaf: `cfpages` (Cloudflare Pages). |
| [`mail/`](mail/CONTEXT.md) | Read a mailbox and triage it. Provider leaf: `gmail`. Auth: [`../auth/gauth.py`](mail/../auth/gauth.py). |
| [`notes/`](notes/CONTEXT.md) | Pages and note databases, read as navigable text. Provider leaf: `notion` (Notion REST API). |
| [`paper/`](paper/CONTEXT.md) | Academic sources and text: search papers, extract text, annotate, check terminology. |
| [`pdf/`](pdf/CONTEXT.md) | A PDF becomes its twin: a sibling folder whose .md holds all the text, every figure described, and the hash that says when it went stale. Provider leaves: `docling`, `pymupdf`. |
| [`sheets/`](sheets/CONTEXT.md) | Spreadsheets, read and edited in place. Provider leaf: `gsheets` (Google Sheets API). |
| [`slides/`](slides/CONTEXT.md) | Presentations, read and edited in place. Provider leaf: `gslides` (Google Slides API); `pptx` builds the masters and layouts the API cannot. |
| [`test/`](test/CONTEXT.md) | The verify-fast suite: every Level 0 check plus the tool unit tests. Zero-token, no network. |
| [`verify/`](verify/CONTEXT.md) | Verification contract + patterns for all code projects: levels T0-T3, script names, dump-oracle rules. Reference |
| [`video/`](video/CONTEXT.md) | Link to navigable text — metadata, captions, transcript, OCR, VLM caption. |
| [`web/`](web/CONTEXT.md) | Reach the open web: search, fetch a page as text, browse and search code hosts, render a page as PNG. |
| [`wos/`](wos/CONTEXT.md) | Tools that act on the workspace itself: spec list, contract check, skill mirrors. |

| File | Interface | API | Description |
|------|-----------|-----|-------------|
| [`SPECS.md`](SPECS.md) | — | — | Rules for `core/tools/` features: family/provider naming, auth-failure protocol, batching, and agent boundaries. |
| [`attachments_util.py`](attachments_util.py) | [`attachments_util.pyi`](attachments_util.pyi) | `safe_name`, `month_dir`, `unique_path`, `prune_old_attachments` | attachments_util.py — shared filename/dir helpers for Core/tools attachment downloaders (gmail, telegram) |
| [`auth/gauth.py`](auth/gauth.py) | [`auth/gauth.pyi`](auth/gauth.pyi) | `grants`, `config_dir`, `get_accounts`, `primary_aliases`, `home_alias` | gauth.py — Google's leaf of the auth family: shared OAuth2 for every Google-backed tool |
| [`auth/grants.txt`](auth/grants.txt) | — | — | Per-tool Google OAuth scopes (`read`, `write`, `consent CLI`), read by `core/tools/auth/gauth.py`. |
| [`deps.txt`](deps.txt) | — | — | External `core/tools` deps (installer, check, feature, symptom); checked by `tools/wos/deps` and `test_deps.py`. |
| [`describe.py`](describe.py) | [`describe.pyi`](describe.pyi) | `Description`, `ocr`, `overlap`, `agy_logged_in`, `describe` | describe.py — shared image describer (`pdf` figures, `video` frames) with OCR overlap check. |
| [`gcli.py`](gcli.py) | [`gcli.pyi`](gcli.pyi) | `run`, `aliases`, `auth_command` | gcli.py — the two things every Google-backed CLI does identically: consent, and fan out over accounts |
| [`notify/telegram`](notify/telegram) | — | — | tell Lucas, on the chat he already reads |
| [`phone/adb`](phone/adb) | — | — | drive an Android phone over adb for design rounds: scroll-capture a screen, set an app's prefs and screenshot it, tile shots into one sheet |
| [`secret_law.py`](secret_law.py) | [`secret_law.pyi`](secret_law.pyi) | `redact_line`, `redact`, `Finding`, `scan_text`, `scan` | secret_law.py — shared secret patterns: transcript `redact()` and file-blocking `scan()`. |
| [`short_name.py`](short_name.py) | [`short_name.pyi`](short_name.pyi) | `mint` | short_name.py — the one line a tool spends on offering `--short-name`: mint a short link for what it created |
| [`tool_law.py`](tool_law.py) | [`tool_law.pyi`](tool_law.pyi) | `require` | tool_law.py — the feature switch for core/tools features: the one guard every CLI entrypoint calls |
| [`worker_guard.py`](worker_guard.py) | [`worker_guard.pyi`](worker_guard.pyi) | `contain`, `memory`, `strays`, `kill_tree`, `guard` | worker_guard.py — kill worker process tree when caller dies or deadline passes. |
| [`workers.py`](workers.py) | [`workers.pyi`](workers.pyi) | `Result`, `table`, `catalog`, `calls`, `cooling` | workers.py — unified outside-worker runner (`core/workers.txt` + `core/models.txt`): resolve, call, classify, log. |
| [`write_approval.py`](write_approval.py) | [`write_approval.pyi`](write_approval.pyi) | `take_code`, `pending_path`, `turn`, `digest`, `request_lines` | write_approval.py — no write token loads until Lucas approved the exact plan it carries out |
<!-- routing:end -->
