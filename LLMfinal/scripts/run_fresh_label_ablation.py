"""Frozen, bounded Free A/B/C label experiment; never used by the web app.

Protocol: {profile: {...}, references_frozen_before_inference: true,
cases: [{id, path, image_sha256, reference: {...}, reference_provenance:
{reviewer_type, independent_human_reviewed: false, output_blind: false}}]}.
Reference provenance can instead be supplied once at the top level. References
are frozen for later scoring, but are never passed into OCR or model functions.

--prepare-only validates and freezes inputs without OCR, credentials or ledger
access. A normal run defaults to local A only. Fresh B/C require both explicit
Free options. Each receives one physical request, the same 45-second timeout,
and no retry. The existing request_json ledger still caps total UTC-day calls.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from eyes import gemini, label_ablation
from eyes.budget import BudgetError, summary as budget_summary
from eyes.config import MODEL, api_mode
from eyes.imaging import prepare_image
from eyes.ocr import read_image
from eyes.personalization import Profile

MAX_NEW_CALLS = 16
TIMEOUT_SECONDS = 45


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def image_path(case):
    value = case.get('path')
    if not isinstance(value, str) or not value:
        raise ValueError('Every case needs a project-local image path.')
    path = (ROOT / value).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():
        raise ValueError('Image paths must exist inside the project.')
    return path


def validate_protocol(value):
    if not isinstance(value, dict) or value.get('references_frozen_before_inference') is not True:
        raise ValueError('Freeze image-visible references before running inference.')
    profile = Profile.model_validate(value.get('profile'))
    cases = value.get('cases')
    if not isinstance(cases, list) or not cases or len(cases) > 100:
        raise ValueError('A protocol needs 1 to 100 explicit cases.')
    ids = set()
    frozen = copy.deepcopy(value)
    frozen['profile'] = profile.model_dump()
    for case in frozen['cases']:
        if not isinstance(case, dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(case.get('id', ''))):
            raise ValueError('Case IDs need safe, nonempty identifiers.')
        if case['id'] in ids:
            raise ValueError('Duplicate case IDs are not allowed.')
        ids.add(case['id'])
        expected = case.get('image_sha256')
        if not isinstance(expected, str) or not re.fullmatch(r'[a-f0-9]{64}', expected):
            raise ValueError('Every original image needs a frozen SHA-256.')
        if sha256(image_path(case).read_bytes()) != expected:
            raise ValueError('A frozen original image changed: ' + case['id'])
        if not isinstance(case.get('reference'), dict) or not case['reference']:
            raise ValueError('Every case needs an explicit reference or UNSCORABLE fields.')
        provenance = case.get('reference_provenance', frozen.get('reference_provenance'))
        if not isinstance(provenance, dict):
            raise ValueError('Reference provenance is required.')
        reviewer = provenance.get('reviewer_type')
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError('Reference reviewer type is required.')
        if any(type(provenance.get(key)) is not bool for key in ['independent_human_reviewed', 'output_blind']):
            raise ValueError('Explicit reference independence and output-blind flags are required.')
        if provenance['independent_human_reviewed'] and (
                not provenance['output_blind'] or re.search(r'assistant|\bai\b', reviewer, re.I)):
            raise ValueError('AI or output-exposed references cannot be independent human gold.')
        case['reference_provenance'] = copy.deepcopy(provenance)
    return frozen


class FreeGate:
    """Bound the request boundary; provider failures count, denials do not.

    gemini.request_json itself reserves the shared ledger before transport.
    This gate does not replace that reservation and never performs a retry.
    """
    def __init__(self, limit):
        self.limit = limit
        self.attempts = 0
        self.quota_stopped = False
        self.budget_stopped = False
        self.events = []
        self.original = gemini.request_json

    def call(self, path, body=None, timeout=TIMEOUT_SECONDS):
        if self.quota_stopped or self.budget_stopped or self.attempts >= self.limit:
            raise BudgetError('This run has stopped new Free requests.')
        if api_mode() != 'free':
            self.budget_stopped = True
            raise BudgetError('The current project is not confirmed Free.')
        if timeout != TIMEOUT_SECONDS:
            raise ValueError('Both model methods require the same 45-second timeout.')
        started = time.perf_counter()
        event = {'request_sha256': label_ablation.digest_json(body), 'timeout_seconds': timeout}
        self.attempts += 1
        try:
            result = self.original(path, body, timeout=timeout)
        except BudgetError:
            self.attempts -= 1  # Shared ledger denial happened before transport.
            self.budget_stopped = True
            raise
        except Exception as error:
            event.update(status='error', error_type=type(error).__name__,
                         http_status=getattr(error, 'status_code', None),
                         seconds=round(time.perf_counter() - started, 6))
            self.events.append(event)
            if getattr(error, 'status_code', None) == 429:
                self.quota_stopped = True
            raise
        event.update(status='response_received', raw_response=result,
                     seconds=round(time.perf_counter() - started, 6))
        self.events.append(event)
        return result


def source_files(protocol_path):
    return sorted({*list((ROOT / 'src/eyes').glob('*.py')),
                   ROOT / 'prompts/extract_product_v2.txt', Path(__file__).resolve(),
                   protocol_path.resolve()})


def freeze(protocol_path, output):
    raw = protocol_path.read_bytes()
    protocol = validate_protocol(json.loads(raw.decode('utf-8-sig')))
    output = output.resolve()
    if not output.is_relative_to((ROOT / 'experiments').resolve()):
        raise ValueError('Save runs in a new project experiments directory.')
    output.mkdir(parents=True, exist_ok=False)
    files = {str(path): sha256(path.read_bytes()) for path in source_files(protocol_path)}
    for path in source_files(protocol_path):
        relative = path.relative_to(ROOT) if path.is_relative_to(ROOT) else Path('external_protocol') / path.name
        target = output / 'source_snapshot' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    write_json(output / 'frozen_protocol.json', protocol)
    write_json(output / 'frozen_config.json', {
        'protocol_sha256': sha256(raw), 'model': MODEL, 'ablation_version': label_ablation.VERSION,
        'sources': files, 'methods': list(label_ablation.METHODS),
        'timeout_seconds_per_model_request': TIMEOUT_SECONDS, 'requests_per_method_case': 1,
        'retry_count': 0, 'normalization_and_base_ocr_once_per_case': True,
        'model_execution_order': 'B,C for even case index; C,B for odd case index',
        'references_sent_to_models': False, 'product_db_used': False,
        'reference_claims_are_self_reported': True,
        'created_at_utc': datetime.now(timezone.utc).isoformat(),
    })
    return protocol, files


def run(protocol_path, output, *, allow_free_generation=False, max_new_calls=0, prepare_only=False):
    if type(max_new_calls) is not int or not 0 <= max_new_calls <= MAX_NEW_CALLS:
        raise ValueError('New physical requests must be between 0 and 16.')
    if max_new_calls and not allow_free_generation:
        raise ValueError('A nonzero limit requires --allow-free-generation.')
    if prepare_only and max_new_calls:
        raise ValueError('Prepare-only must not reserve or request model calls.')
    protocol, frozen_sources = freeze(protocol_path, output)
    output = output.resolve()
    write_json(output / 'execution_options.json', {
        'prepare_only': prepare_only, 'allow_free_generation': allow_free_generation,
        'max_new_calls': max_new_calls, 'no_retry': True,
        'timestamp_utc': datetime.now(timezone.utc).isoformat(),
    })
    if prepare_only:
        result = {'status': 'prepared_not_executed', 'inputs': len(protocol['cases']),
                  'new_physical_calls': 0, 'new_ocr_calls': 0, 'predictions': 0}
        write_json(output / 'summary.json', result)
        return result
    if max_new_calls and api_mode() != 'free':
        raise ValueError('Fresh inference requires the currently confirmed Free project.')
    before = budget_summary() if max_new_calls else None
    profile = Profile(**protocol['profile'])
    gate = FreeGate(max_new_calls)
    rows = []
    ocr_calls = 0

    def keep(row):
        rows.append(row)
        write_json(output / 'predictions.json', rows)
        print(json.dumps({k: row.get(k) for k in ['id', 'method', 'status', 'physical_calls']}, ensure_ascii=False), flush=True)

    with patch('eyes.gemini.request_json', side_effect=gate.call):
        for index, case in enumerate(protocol['cases']):
            data = image_path(case).read_bytes()
            if sha256(data) != case['image_sha256']:
                raise ValueError('A frozen original image changed during this run: ' + case['id'])
            prepared_start = time.perf_counter()
            try:
                prepared, meta = prepare_image(data)
                image_preparation_seconds = time.perf_counter() - prepared_start
                ocr_start = time.perf_counter()
                ocr_calls += 1
                original_ocr = read_image(prepared)
                ocr_seconds = time.perf_counter() - ocr_start
                evidence = label_ablation.common_ocr(original_ocr)
                common = {'image_meta': meta, 'original_sha256': case['image_sha256'],
                          'ocr': evidence, 'ocr_sha256': label_ablation.digest_json(evidence),
                          'ocr_cache_hit': bool(original_ocr.get('cache_hit')),
                          'ocr_seconds_this_run': round(ocr_seconds, 6),
                          'ocr_historical_seconds': original_ocr.get('latency_seconds'),
                          'image_preparation_seconds': round(image_preparation_seconds, 6),
                          'shared_preparation_seconds': round(time.perf_counter() - prepared_start, 6)}
                write_json(output / 'inputs' / (case['id'] + '.json'), common)
            except Exception as error:
                for method in label_ablation.METHODS:
                    keep({'id': case['id'], 'method': method, 'status': 'input_error',
                          'error_type': type(error).__name__, 'physical_calls': 0,
                          'wall_seconds': round(time.perf_counter() - prepared_start, 6)})
                continue
            model_order = list(label_ablation.METHODS[1:])
            if index % 2:
                model_order.reverse()
            for method in [label_ablation.METHODS[0], *model_order]:
                started = time.perf_counter()
                calls_before = gate.attempts
                events_before = len(gate.events)
                base = {'id': case['id'], 'method': method,
                        'ocr_sha256': common['ocr_sha256'],
                        'normalized_image_sha256': meta['sha256']}
                if method != label_ablation.METHODS[0] and not max_new_calls:
                    keep({**base, 'status': 'unavailable_without_generation', 'physical_calls': 0, 'wall_seconds': 0})
                    continue
                if method != label_ablation.METHODS[0] and (
                        gate.quota_stopped or gate.budget_stopped or gate.attempts >= gate.limit):
                    keep({**base, 'status': 'blocked_by_request_limit', 'physical_calls': 0, 'wall_seconds': 0})
                    continue
                try:
                    if method == label_ablation.METHODS[0]:
                        fact = label_ablation.run_rules(copy.deepcopy(evidence), meta['sha256'][:16], profile.model_copy(deep=True))
                    else:
                        fact = label_ablation.run_model(method, prepared, copy.deepcopy(evidence), meta['sha256'][:16],
                                                         profile.model_copy(deep=True), allow_generation=True, timeout=TIMEOUT_SECONDS)
                    row = {**base, **fact, 'status': 'complete'}
                except Exception as error:
                    row = {**base, 'status': 'blocked_by_budget' if isinstance(error, BudgetError) else 'error',
                           'error_type': type(error).__name__, 'http_status': getattr(error, 'status_code', None)}
                    # A malformed model response is retained even if parsing failed.
                    received = [event['raw_response'] for event in gate.events[events_before:] if 'raw_response' in event]
                    if received:
                        row['raw_response'] = received[-1]
                # B never consumes OCR, so do not charge the shared OCR time
                # to that direct-vision baseline. A/C pay the same snapshot.
                preparation_charged = (common['image_preparation_seconds'] if method == label_ablation.METHODS[1]
                                       else common['shared_preparation_seconds'])
                method_seconds = time.perf_counter() - started
                row.update(physical_calls=gate.attempts - calls_before,
                           wall_seconds=round(method_seconds, 6),
                           shared_preparation_charged_seconds=preparation_charged,
                           end_to_end_seconds=round(method_seconds + preparation_charged, 6),
                           request_events=gate.events[events_before:])
                keep(row)
    changed = [name for name, expected in frozen_sources.items()
               if not Path(name).is_file() or sha256(Path(name).read_bytes()) != expected]
    by_method = {}
    for method in label_ablation.METHODS:
        chosen = [r for r in rows if r['method'] == method]
        by_method[method] = {'complete': sum(r['status'] == 'complete' for r in chosen),
                             'total_inputs': len(protocol['cases']),
                             'completion_rate': sum(r['status'] == 'complete' for r in chosen) / len(protocol['cases']),
                             'statuses': {state: sum(r['status'] == state for r in chosen) for state in sorted({r['status'] for r in chosen})}}
    completed = {(r['id'], r['method']) for r in rows if r['status'] == 'complete'}
    paired = [c['id'] for c in protocol['cases'] if all((c['id'], m) in completed for m in [label_ablation.METHODS[0], label_ablation.METHODS[2]])]
    result = {'status': 'executed' if not changed else 'invalidated_source_changed',
              'inputs': len(protocol['cases']), 'methods': by_method, 'paired_A_C_ids': paired,
              'all_three_complete_ids': [c['id'] for c in protocol['cases'] if all((c['id'], m) in completed for m in label_ablation.METHODS)],
              'new_physical_calls': gate.attempts, 'max_new_calls': max_new_calls,
              'base_ocr_invocations': ocr_calls, 'quota_stopped': gate.quota_stopped,
              'budget_stopped': gate.budget_stopped, 'budget_before': before,
              'budget_after': budget_summary() if max_new_calls else None,
              'source_files_changed': changed, 'quality_metrics': None,
              'scope': 'Completion and provenance only. References may be nonindependent. Times are segmented measurements: normalization is charged to all methods, shared OCR only to A/C. Cached OCR time is not fresh OCR latency. No quality or safety claim is made.'}
    write_json(output / 'summary.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--allow-free-generation', action='store_true')
    parser.add_argument('--max-new-calls', type=int, default=0)
    args = parser.parse_args()
    output = args.output or ROOT / 'experiments/fresh_label_ablation' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    result = run(args.protocol.resolve(), output, allow_free_generation=args.allow_free_generation,
                 max_new_calls=args.max_new_calls, prepare_only=args.prepare_only)
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
