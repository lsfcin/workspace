# Deterministic Level-of-Detail (interface/summary) cache and telemetry for code files.
import ast
import datetime
import hashlib
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platform_law import rel, scratch_root, session_state  # noqa: E402

COMMENT_PREFIX = {
	'.py': '#', '.ts': '//', '.tsx': '//', '.js': '//',
	'.dart': '//', '.tex': '%', '.csv': '#', '.tsv': '#',
}
LOD_FOOTER_RE = re.compile(r'^#\s*LOD:\s*(\w+)\s+of\s+(.+?)\s+\(\d+L,\s*[\d.]+ KB\)')


def lod_dir() -> Path:
	cache = scratch_root() / 'wos-lod'
	cache.mkdir(parents=True, exist_ok=True)
	return cache


def _first_doc(node: ast.AST) -> str:
	doc = ast.get_docstring(node)  # type: ignore[arg-type]
	if not doc:
		return ''
	for line in doc.splitlines():
		s = line.strip()
		if s:
			return s[:100] + ('...' if len(s) > 100 else '')
	return ''


def _fn_sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
	prefix = 'async def' if isinstance(node, ast.AsyncFunctionDef) else 'def'
	ret = f' -> {ast.unparse(node.returns)}' if node.returns else ''
	return f'{prefix} {node.name}({ast.unparse(node.args)}){ret}'


def _assign_lines(node: ast.Assign | ast.AnnAssign) -> tuple[str, str]:
	if isinstance(node, ast.AnnAssign):
		name = ast.unparse(node.target)
		ann = ast.unparse(node.annotation)
		iface = f'{name}: {ann}'
		if node.value is None:
			return iface, f'{iface}  # L{node.lineno}'
		val = ast.unparse(node.value)
		val = val[:77] + '...' if len(val) > 80 else val
		return f'{iface} = ...', f'{iface} = {val}  # L{node.lineno}'
	names = ', '.join(ast.unparse(t) for t in node.targets)
	val = ast.unparse(node.value)
	val = val[:77] + '...' if len(val) > 80 else val
	return f'{names}: ...', f'{names} = {val}  # L{node.lineno}'


def build_py_ast(target: Path, text: str | None = None) -> tuple[str, str] | None:
	try:
		raw = text if text is not None else target.read_text(encoding='utf-8', errors='replace')
		tree = ast.parse(raw)
	except (OSError, SyntaxError):
		return None
	iface_out: list[str] = []
	sum_out: list[str] = []
	if doc := _first_doc(tree):
		sum_out.append(f'"""{doc}"""')
	has_symbol = False
	for node in tree.body:
		if isinstance(node, (ast.Assign, ast.AnnAssign)):
			has_symbol = True
			il, sl = _assign_lines(node)
			iface_out.append(il)
			sum_out.append(sl)
		elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
			has_symbol = True
			sig = _fn_sig(node)
			iface_out.append(f'{sig}: ...')
			sum_out.append(f'{sig}: ...  # L{node.lineno}-{node.end_lineno or node.lineno}')
			if fdoc := _first_doc(node):
				sum_out.append(f'    """{fdoc}"""')
		elif isinstance(node, ast.ClassDef):
			has_symbol = True
			bases = [ast.unparse(b) for b in node.bases]
			bases += [f'{k.arg}={ast.unparse(k.value)}' if k.arg else f'**{ast.unparse(k.value)}' for k in node.keywords]
			hdr = f'class {node.name}({", ".join(bases)})' if bases else f'class {node.name}'
			sum_out.append(f'{hdr}:  # L{node.lineno}-{node.end_lineno or node.lineno}')
			if cdoc := _first_doc(node):
				sum_out.append(f'    """{cdoc}"""')
			methods = [c for c in node.body if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))]
			cassigns = [c for c in node.body if isinstance(c, (ast.Assign, ast.AnnAssign))]
			if not methods and not cassigns:
				iface_out.append(f'{hdr}: ...')
			else:
				iface_out.append(f'{hdr}:')
				for ca in cassigns:
					il, sl = _assign_lines(ca)
					iface_out.append(f'    {il}')
					sum_out.append(f'    {sl}')
				for m in methods:
					msig = _fn_sig(m)
					iface_out.append(f'    {msig}: ...')
					sum_out.append(f'    {msig}: ...  # L{m.lineno}-{m.end_lineno or m.lineno}')
					if mdoc := _first_doc(m):
						sum_out.append(f'        """{mdoc}"""')
	if not has_symbol:
		return None
	return '\n'.join(iface_out) + '\n', '\n'.join(sum_out) + '\n'


def write_code_lod(target: Path, stub: Path | None, state: str, text: str | None = None) -> tuple[Path, Path | None] | None:
	try:
		st = target.stat()
		raw = text if text is not None else target.read_text(encoding='utf-8', errors='replace')
	except OSError:
		return None
	lines = len(raw.splitlines())
	size_kb = f'{st.st_size / 1024:.1f}'
	stub_mtime = stub.stat().st_mtime_ns if stub and stub.is_file() else 0
	key = f'{target}:{st.st_mtime_ns}:{st.st_size}:{stub_mtime}'
	digest = hashlib.sha1(key.encode('utf-8')).hexdigest()[:12]
	cache = lod_dir()

	if target.suffix == '.py':
		parsed = build_py_ast(target, raw)
		summary_path: Path | None = None
		if parsed is not None:
			ast_iface, ast_summary = parsed
			summary_path = cache / f'{digest}-{target.stem}.summary.py'
			if not summary_path.is_file():
				s_footer = (
					f'\n# LOD: summary of {target} ({lines}L, {size_kb} KB) — levels: interface | summary | full\n'
					f'# Next: pass offset/limit (or StartLine/EndLine) on {target} for a slice, or repeat Read on {target} for full file.\n'
				)
				summary_path.write_text(ast_summary.rstrip() + '\n' + s_footer, encoding='utf-8', newline='\n')
		if state == 'current' and stub and stub.is_file():
			iface_body = stub.read_text(encoding='utf-8', errors='replace').rstrip()
		elif parsed is not None:
			iface_body = ast_iface.rstrip()
		else:
			return None
		iface_path = cache / f'{digest}-{target.stem}.interface.py'
		if not iface_path.is_file():
			if summary_path is not None:
				i_footer = (
					f'\n# LOD: interface of {target} ({lines}L, {size_kb} KB) — levels: interface | summary | full\n'
					f'# Next: Read {summary_path} for summary (line ranges, docstrings, constants), '
					f'pass offset/limit (or StartLine/EndLine) on {target} for a slice, or repeat Read on {target} for full file.\n'
				)
			else:
				i_footer = (
					f'\n# LOD: interface of {target} ({lines}L, {size_kb} KB) — levels: interface | full\n'
					f'# Next: pass offset/limit (or StartLine/EndLine) on {target} for a slice, or repeat Read on {target} for full file.\n'
				)
			iface_path.write_text(iface_body + '\n' + i_footer, encoding='utf-8', newline='\n')
		return iface_path, summary_path

	if state != 'current' or not stub or not stub.is_file():
		return None
	prefix = COMMENT_PREFIX.get(target.suffix.lower(), '#')
	iface_path = cache / f'{digest}-{stub.name}'
	if not iface_path.is_file():
		body = stub.read_text(encoding='utf-8', errors='replace').rstrip()
		footer = (
			f'\n{prefix} LOD: interface of {target} ({lines}L, {size_kb} KB) — levels: interface | full\n'
			f'{prefix} Next: pass offset/limit (or StartLine/EndLine) on {target} for a slice, or repeat Read on {target} for full file.\n'
		)
		iface_path.write_text(body + '\n' + footer, encoding='utf-8', newline='\n')
	return iface_path, None


def source_from_lod(lod_path: Path) -> tuple[str, Path] | None:
	try:
		lines = lod_path.read_text(encoding='utf-8', errors='replace').splitlines()[-4:]
	except OSError:
		return None
	for line in lines:
		if m := LOD_FOOTER_RE.match(line):
			return m.group(1), Path(m.group(2))
	return None


def record_lod_event(session_id: str, kind: str, level: str, target: Path | str,
                     orig_bytes: int, served_bytes: int) -> None:
	if not session_id:
		return
	log = Path(os.environ.get('WOS_LOD_LOG') or session_state('lod-events.tsv'))
	try:
		log.parent.mkdir(parents=True, exist_ok=True)
		row = f'{datetime.date.today().isoformat()}\t{session_id}\t{kind}\t{level}\t{rel(str(target))}\t{orig_bytes}\t{served_bytes}\n'
		with open(log, 'a', encoding='utf-8', newline='\n') as fh:
			fh.write(row)
	except OSError:
		pass
