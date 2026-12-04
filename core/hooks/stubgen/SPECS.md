# stubgen — Specs
> Which interface each language gets, what generates it, and the one supported way to lift the size
> cap while you work.

Companion to [`CONTEXT.md`](CONTEXT.md), which routes into this directory. Moved out of [`../SPECS.md`](../SPECS.md) on 2026-09-05: the enforcement layer's spec had grown to 376 lines against a 200 cap, and a rule about what a generator writes belongs beside the generator rather than in the root's law.

## Interface files

Generated interfaces are **local gitignored caches**, never tracked in git (`**/*.pyi`, `**/*.d.ts`, `**/*.dart.api`, `**/*.texif` in `.gitignore`). Python uses on-the-fly AST stubs in `wos-lod/` (`core/hooks/read/code_lod.py`) with no `.pyi` written on disk; `stubs.py` holds the single copy of every generator invocation (`post-edit.sh` calls it on save for JS/TS and `commit/generators.py` refreshes local non-Python caches on commit without staging). `.csvif`/`.tsvif` stay tracked because they carry hand-authored `description:` lines.

| Language | Output | Tool | Notes |
|----------|--------|------|-------|
| Python | ephemeral AST | `code_lod.py` (`ast.parse`) | on-the-fly in `wos-lod/` on Read (no `.pyi` on disk) |
| JavaScript | `.d.ts` | `tsc --allowJs --emitDeclarationOnly` | local gitignored cache; `jsconfig.json` created if missing (IDE use only) |
| TypeScript | `.d.ts` | `tsc --emitDeclarationOnly` | local gitignored cache; `tsconfig.json` created if no ancestor config is found |
| Dart | `.dart.api` | `dart-api-extract.py` | local gitignored cache; public class/mixin/method signatures, Python 3 only |
| LaTeX | `.texif` | `tex-interface-gen.py` | local gitignored cache; structure, equations, floats, citations, TODOs, opening sentences. Also regenerates `labels.md`; a `.bib` edit warns about missing `reviews/<key>.yaml` |
| CSV / TSV | `.csvif` / `.tsvif` | `tools/assets/inspect` | tracked — holds shape/columns + hand-authored `description:` |

The interface (or AST for `.py`) is what the interface-first read gate hands back in place of the source ([`../SPECS.md`](../SPECS.md) § One dispatcher), so a language with no row here has that gate switched **off** for its files — `read/pre-read.py` says so out loud rather than passing silently.

## Lifting the size cap while you work

**Edit `BLOCK_LINES` in [`../limits.env`](../limits.env), do the operation, revert.** Both `checks/size-gate.py` and `checks/line_counts.py` read it immediately, so there is no second switch and no per-file exemption to forget to remove. That is the only supported bypass: a marker on the file would outlive the operation, which is how an exemption becomes a permanent one.
