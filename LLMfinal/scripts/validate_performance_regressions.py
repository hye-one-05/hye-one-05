"""Run existing regressions without replacing their historical UI evidence."""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    directory = (ROOT / sys.argv[1]).resolve()
    assert directory.is_relative_to((ROOT / 'experiments/performance_20261128').resolve())
    node = Path(os.environ['EYES_NODE_EXECUTABLE'])
    env = {**os.environ, 'EYES_OFFLINE_DEMO': '1',
           'EYES_PERF_OUTPUT': directory.relative_to(ROOT).as_posix(),
           'PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK': 'True'}
    python_only = '--python-only' in sys.argv[2:]
    wrapper = """const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const filename=path.resolve('scripts/check_entry_admin.cjs');
const original=fs.readFileSync(filename,'utf8');
const changed=original.replace("'experiments/laptop_service/entry_admin'",JSON.stringify(process.env.EYES_PERF_OUTPUT+'/entry_admin'));
if(changed===original)throw Error('QA evidence redirect did not match');
const task=new Module(filename,module);task.filename=filename;task.paths=module.paths;task._compile(changed,filename);
"""
    commands = [('python', [sys.executable, '-X', 'utf8', '-m', 'unittest', 'discover', '-s', 'tests', '-q']),
                ('speech', [str(node), 'tests/test_speech_output.cjs']),
                ('requests', [str(node), 'tests/test_analysis_requests.cjs']),
                ('entry_admin', [str(node), '-e', wrapper])]
    if python_only:
        commands = commands[:1]
    files = [*sorted((ROOT / 'tests').glob('test_*.*')), ROOT / 'scripts/check_entry_admin.cjs']
    hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    results = []
    for name, command in commands:
        if name == 'entry_admin':
            # This UI harness owns 8790; never reuse an existing service there.
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 8790))
        selected_env = dict(env)
        if name == 'python':
            # Provider/free-policy tests explicitly mock transport and exercise
            # normal Free configuration; offline mode prevents that test path.
            selected_env.pop('EYES_OFFLINE_DEMO', None)
        run = subprocess.run(command, cwd=ROOT, env=selected_env, capture_output=True, text=True, encoding='utf-8', timeout=240,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        log = run.stdout + '\n' + run.stderr
        log_name = 'python_standard_regression.log' if python_only else name + '_regression.log'
        (directory / log_name).write_text(log, encoding='utf-8')
        result = {'name': name, 'exit_code': run.returncode, 'passed': run.returncode == 0}
        match = re.search(r'Ran (\d+) tests', log)
        if match:
            result['tests'] = int(match[1])
        try:
            result['last_json'] = json.loads(run.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            pass
        results.append(result)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    report = {'results': results, 'source_hashes': hashes,
              'all_passed': all(r['passed'] for r in results),
              'scope': 'Existing unit/integration regressions and real isolated auth/admin UI with synthetic webcam/TTS. '
                       'Automated axe checks do not substitute for real screenreader or listening validation.'}
    report_name = 'regressions_standard_python.json' if python_only else 'regressions.json'
    (directory / report_name).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if not report['all_passed']:
        raise AssertionError('Inspect preserved regression logs')


if __name__ == '__main__':
    main()
