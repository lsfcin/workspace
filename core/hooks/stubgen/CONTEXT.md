# stubgen
> Interface stubs and paper templates, generated on save and on commit.

<!-- routing:start -->
## Routing

| File | API | Description |
|------|-----|-------------|
| `SPECS.md` | — | Which interface each language gets, what generates it, and the one supported way to lift the size cap while you work. |
| `dart-api-extract.py` | `extract`, `main` | Extract public Dart API surface into a compact .dart.api stub file |
| `paper-template.py` | `apply_template`, `main` | Initialize or adapt an `academy/papers/<name>/` directory (`new` | `adapt`). |
| `stubs.py` | `interface_for`, `stub_out_dir`, `find_stubgen`, `emit_pyi`, `emit_dts` | Generate the interface for ONE file: the single copy of every stub-generator invocation. |
| `tex-interface-gen.py` | `write_interface`, `check_relationships`, `regenerate_labels`, `bib_check`, `main` | Generate .texif interfaces, labels.md, and bib/review checks. |
| `tex_interface_parser.py` | `line_of`, `extract_braced`, `extract_caption`, `first_prose_snippet`, `find_paper_root` | LaTeX source parser for tex-interface-gen.py. Extracts structure, equations, floats, citations, labels, and inputs. |
<!-- routing:end -->
