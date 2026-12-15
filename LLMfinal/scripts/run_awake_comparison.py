"""Keep Windows automatic idle sleep off only while an owned comparison runs.

Does not change the power plan, keep the screen on, or override manual/lid sleep.
All arguments after -- are passed unchanged to compare_hf_vlm.py.
"""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


def main():
    arguments = sys.argv[1:]
    if not arguments or arguments[0] != '--' or '--output' not in arguments:
        raise ValueError('Use -- followed by comparison arguments, including a new --output.')
    forwarded = arguments[1:]
    output = (ROOT / forwarded[forwarded.index('--output')+1]).resolve()
    if not output.is_relative_to((ROOT/'experiments').resolve()) or output.exists():
        raise ValueError('Use a new comparison directory inside experiments.')
    record = {'wrapper_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'pid': os.getpid(), 'started_utc': datetime.now(timezone.utc).isoformat(),
              'method': 'SetThreadExecutionState ES_CONTINUOUS|ES_SYSTEM_REQUIRED; no display request',
              'power_plan_changed': False, 'manual_or_lid_sleep_blocked': False,
              'idle_sleep_request_active': False}
    kernel = ctypes.windll.kernel32 if os.name == 'nt' else None
    if kernel:
        kernel.SetThreadExecutionState.argtypes = [ctypes.c_uint]
        kernel.SetThreadExecutionState.restype = ctypes.c_uint
        if not kernel.SetThreadExecutionState(0x80000001):
            raise OSError('Unable to request idle-sleep prevention; no model call made.')
        record['idle_sleep_request_active'] = True
    saved_argv = sys.argv
    try:
        sys.argv = [str(ROOT/'scripts/compare_hf_vlm.py'), *forwarded]
        runpy.run_path(sys.argv[0], run_name='__main__')
    finally:
        sys.argv = saved_argv
        if kernel:
            record['idle_sleep_request_released'] = bool(kernel.SetThreadExecutionState(0x80000000))
        record['finished_utc'] = datetime.now(timezone.utc).isoformat()
        if output.is_dir():
            (output/'idle_sleep_guard.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
