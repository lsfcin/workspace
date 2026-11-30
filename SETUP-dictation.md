# Setup — desktop dictation
> Speak instead of type, anywhere on the desktop: `Alt+V` records, local faster-whisper transcribes,
> the text lands at the cursor, and `Alt+Shift+V` types the last dictation again. GNOME on Linux only.
> feature: dictation
> enforced-by: core/tools/test/workspace/test_setup_executable.py

The five-part contract: [`SETUP.md`](SETUP.md). The tool is [`core/tools/audio`](core/tools/audio/CONTEXT.md);
shortcuts and timeouts are `core/tools/audio/config.json`, overridden per machine by
`outputs/state/stt/config.json`. Why it reuses the bot's engine rather than a separate daemon:
[`branches/tweaks/SETUP.md`](branches/tweaks/SETUP.md) § Ditado por voz local.

**A dictation is never lost.** Every one is logged to `outputs/state/stt/dictations.jsonl` whether or
not it reached a text field; `Alt+Shift+V` types the newest again at the cursor, and the tray menu
copies it to the clipboard. The clipboard is otherwise never touched.

<!-- steps:start -->

## Dictation service and shortcuts
> feature: `dictation` · agent: yes

`dictate install` owns everything outside the repo: four systemd `--user` units
(`wos-stt.service`, the shared transcription daemon the bot also uses; `wos-ibus.service`, the
IBus (Intelligent Input Bus) engine that types at the cursor; the daily `wos-stt-learn` timer) and
two GNOME custom shortcuts. Units are rendered from this clone's path and `config.json`, so moving
the clone or editing the config is followed by re-running it. On a machine without GNOME, systemd,
PipeWire or IBus it refuses and names what is missing; Windows and macOS are not built yet
(ROADMAP `[stt-desktop-ux]`).

**Precondition** `core/run tools/audio/dictate status`: `sttd_alive` and `ibus_alive` both `true`

**Install**
```bash
sudo apt install pipewire-bin wl-clipboard ibus python3-gi
core/run tools/audio/dictate install          # --force binds over a conflicting GNOME shortcut
```

**Verify** — focus a text field, press `Alt+V`, speak, press `Alt+V` again: the text appears. Click
anywhere that is not a text field, dictate again, then focus a field and press `Alt+Shift+V`: the
lost dictation appears. `journalctl --user -u wos-ibus -n 50` if nothing is typed.

**Switch off** — `core/run tools/audio/dictate uninstall` stops and removes the units and shortcuts,
then `core/run tools/wos/features --off dictation`. The bot keeps working: without the daemon it loads
the model in its own process.

<!-- steps:end -->
