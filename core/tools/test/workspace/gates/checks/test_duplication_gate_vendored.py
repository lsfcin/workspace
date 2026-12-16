"""The duplication gate exempts staged files listed in vendored.txt and still refuses authored ones."""
import json
import os
import subprocess
import sys
from pathlib import Path

GATE = Path(__file__).resolve().parents[5] / 'hooks' / 'checks' / 'check-duplication.py'


def judge(tmp_path, first, second, staged):
    """Run the gate in a fresh repo where a stub jscpd reports one clone."""
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    clone = {'duplicates': [{'lines': 12, 'firstFile': {'name': str(tmp_path / first), 'start': 1},
                             'secondFile': {'name': str(tmp_path / second), 'start': 40}}]}
    (tmp_path / 'clone.json').write_text(json.dumps(clone), encoding='utf-8', newline='\n')
    stub = tmp_path / 'bin' / 'npx'
    stub.parent.mkdir()
    stub.write_text(f'#!/bin/sh\nwhile [ "$1" != --output ]; do shift; done\n'
                    f'cp "{tmp_path}/clone.json" "$2/jscpd-report.json"\n', encoding='utf-8', newline='\n')
    stub.chmod(0o755)
    env = {**os.environ, 'PATH': f'{stub.parent}{os.pathsep}{os.environ["PATH"]}'}
    return subprocess.run([sys.executable, str(GATE)], input=staged, cwd=tmp_path, env=env,
                          capture_output=True, text=True, encoding='utf-8').returncode


def test_vendored_clone_passes(tmp_path):
    name = 'studies/vendor/TransformControls.js'
    assert judge(tmp_path, name, name, name) == 0


def test_authored_clone_is_refused(tmp_path):
    assert judge(tmp_path, 'studies/a.js', 'studies/a.js', 'studies/a.js') == 1


def test_authored_copy_of_vendored_code_is_refused(tmp_path):
    assert judge(tmp_path, 'studies/vendor/TransformControls.js', 'studies/a.js', 'studies/a.js') == 1
