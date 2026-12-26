# quota_sources
> Stdlib-only data model, cache, renderer, and provider adapters for `core/tools/quota_meter.py`.

Never import `delegate`, `workers`, or `pool` here. Tests live in `core/tools/test/quota/`.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `quota_agy.py` | `run_subprocess`, `fetch_agy` | subprocess runner with process-group kill and Antigravity (agy) quota adapter. |
| `quota_cache.py` | `merge_cache_state`, `update_cache` | atomic local cache outside the repo with flock locking and observed_at merge. |
| `quota_codex.py` | `fetch_codex` | Codex live app-server JSON-RPC adapter and honest JSONL fallback. |
| `quota_http.py` | `resolve_runtime`, `finite_float`, `http_get_json`, `read_auth_json`, `read_opencode_key` | shared stdlib HTTP JSON and auth_ref resolution helpers for quota adapters. |
| `quota_model.py` | `as_utc`, `sanitize_detail`, `utc_stamp`, `Account`, `Bucket` | core data model and sanitization helpers for universal quota snapshots. |
| `quota_ollama.py` | `fetch_ollama` | Ollama Cloud honest usage_only quota adapter. |
| `quota_opencode.py` | `fetch_opencode` | OpenCode local stats and unobservable configured providers inventory. |
| `quota_openrouter.py` | `fetch_openrouter` | OpenRouter multi-key quota adapter with creator_user_id deduplication. |
| `quota_render.py` | `render_human` | compact human table renderer for universal quota snapshots. |
<!-- routing:end -->
