"""Read frozen HF/Gemini diagnostics and write a new JSON/Korean Markdown summary.

No inference, OCR, service API, cache update, or raw model-text export occurs.
Example: python -B scripts/summarize_hf_comparison.py --output experiments/hf_summary_final
Only existing direct-child run directories with frozen_config.json are read.
--correction-manifest PATH optionally adds a separately labelled, audited composite.
It never edits the original or replacement run, and never replaces model failures.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
METHODS = ('OCR_RULES', 'GEMINI_CACHED', 'HF_LOCAL')
POSITIVE = {'CONTAINS', 'MAY_CONTAIN'}
CORE_COUNTS = ('decision_correct', 'decision_total', 'known_positive_recalled',
               'known_positive_total', 'allergy_omissions', 'unsupported_positive_decisions',
               'sugar_value_basis_correct', 'sugar_cases', 'known_sugar_recalled', 'known_sugar_total')
GENERATION_KEYS = ('temperature', 'top_p', 'top_k', 'min_p', 'presence_penalty',
                   'repeat_penalty', 'seed', 'max_tokens', 'cache_prompt')
FIELD_NAMES = {'product_name', 'net_quantity', 'ingredients', 'sugar', 'status', 'value',
               'value_g', 'basis', 'evidence_text', 'allergen_label_status',
               'allergen_declarations', 'allergen', 'kind', 'ingredient_mentions',
               'ingredient_text', 'source_kind', 'percent', 'needs_additional_image',
               'requested_region', 'variant_ambiguous', 'identity_conflict', 'ambiguity_note'}
_SCHEMAS = {}


def digest_json(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def identifier(value):
    """Only identifiers, never arbitrary configuration/error/model text, enter exports."""
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{1,180}', value) else None


def ratio(numerator, denominator):
    return round(numerator / denominator, 6) if denominator else None


def timing(values):
    values = [float(x) for x in values if number(x) and x >= 0]
    return {'measured_cases': len(values), 'mean_seconds': statistics.mean(values) if values else None,
            'median_seconds': statistics.median(values) if values else None}


class Reads:
    """Hash every read and detect an active run changing during inspection."""
    def __init__(self):
        self.hashes = {}

    def bytes(self, path):
        path = Path(path).resolve()
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if path in self.hashes and self.hashes[path] != digest:
            raise ValueError('Input changed while reading.')
        self.hashes[path] = digest
        return content

    def json(self, path):
        return json.loads(self.bytes(path).decode('utf-8-sig'))

    def sha(self, path):
        self.bytes(path)
        return self.hashes[Path(path).resolve()]

    def unchanged(self):
        try:
            return all(hashlib.sha256(path.read_bytes()).hexdigest() == digest
                       for path, digest in self.hashes.items())
        except OSError:
            return False


def inside(project, relative):
    path = (project / relative).resolve()
    if not path.is_relative_to(project.resolve()):
        raise ValueError('Input path is outside the project.')
    return path


def load_schema(run, config, project, reads, integrity):
    relative = 'src/eyes/schemas.py'
    expected = config.get('source_hashes', {}).get(relative)
    snapshot = run / 'source_snapshot' / relative
    path = snapshot if snapshot.is_file() else project / relative
    if not expected or not path.is_file() or reads.sha(path) != expected:
        integrity.append('semantic_schema_definition_unverified')
        return None
    if expected not in _SCHEMAS:
        name = '_eyes_frozen_schema_' + expected[:20]
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        # Prevent bytecode writes next to historical snapshot inputs.
        previous = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            spec.loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = previous
        _SCHEMAS[expected] = module.ProductObservation
    return _SCHEMAS[expected]


def semantic_error(error):
    message = error.get('msg', '')
    if 'Unconfirmed text must have null' in message:
        kind = 'unconfirmed_text_has_nonnull_data'
    elif 'Unconfirmed sugar must use null' in message:
        kind = 'unconfirmed_sugar_has_nonnull_data'
    elif 'Visible text requires' in message:
        kind = 'visible_text_missing_value_or_evidence'
    elif 'Sugar requires' in message:
        kind = 'visible_sugar_missing_value_basis_or_evidence'
    elif 'unseen allergen label' in message:
        kind = 'unseen_label_has_declarations'
    elif 'additional image' in message or 'region' in message:
        kind = 'followup_policy_inconsistency'
    else:
        kind = identifier(error.get('type')) or 'validation_error'
    field = next((x for x in error.get('loc', ()) if x in FIELD_NAMES), 'observation')
    return field + ':' + kind


def audit_text(text, finish, schema):
    result = {'finish_reason': finish if finish in {'stop', 'length'} else 'other',
              'json_syntax_valid': False, 'semantic_valid': None if schema is None else False,
              'semantic_errors': []}
    if not isinstance(text, str):
        return result
    try:
        json.loads(text)
        result['json_syntax_valid'] = True
    except (ValueError, TypeError):
        return result
    if schema is not None:
        try:
            schema.model_validate_json(text)
            result['semantic_valid'] = True
        except ValueError as error:
            if hasattr(error, 'errors'):
                result['semantic_errors'] = [semantic_error(item) for item in error.errors()]
            else:
                result['semantic_errors'] = ['observation:validation_error']
    return result


def audit_response(response, backend, schema):
    if backend == 'HF_LOCAL':
        choice = (response.get('choices') or [{}])[0]
        text = choice.get('message', {}).get('content')
        finish = choice.get('finish_reason')
    else:
        choice = (response.get('candidates') or [{}])[0]
        text = ''.join(part.get('text', '') for part in choice.get('content', {}).get('parts', [])
                       if not part.get('thought'))
        finish = 'stop' if choice.get('finishReason') == 'STOP' else 'length' if choice.get('finishReason') == 'MAX_TOKENS' else 'other'
    return audit_text(text, finish, schema)


def audit_totals(audits, rows, planned):
    values = list(audits.values())
    errors = Counter(item for value in values for item in value['semantic_errors'])
    return {'planned_cases': planned, 'response_files_or_cached_responses': len(values),
            'finish_stop': sum(x['finish_reason'] == 'stop' for x in values),
            'finish_length': sum(x['finish_reason'] == 'length' for x in values),
            'json_syntax_passes': sum(x['json_syntax_valid'] for x in values),
            'semantic_validation_available': all(x['semantic_valid'] is not None for x in values) if values else False,
            'pydantic_full_contract_passes': sum(x['semantic_valid'] is True for x in values),
            'completed_after_parser_and_grounding': sum(x.get('status') == 'complete' for x in rows),
            'completed_with_parser_corrections': sum(x.get('status') == 'complete' and bool(x.get('parsing_notes')) for x in rows),
            'completed_only_after_semantic_recovery': sum(x.get('status') == 'complete' and audits.get(x['id'], {}).get('semantic_valid') is False for x in rows),
            'semantic_error_field_counts': dict(sorted(errors.items()))}


def denominators(reference, profile):
    allergens = [x for x in profile.get('allergens', [])
                 if reference.get('allergen_scoreable', {}).get(x, True)]
    sugar = profile.get('sugar_limit_g_per_100g') is not None and reference.get('sugar_scoreable', True)
    return {'decision_total': len(allergens),
            'known_positive_total': sum(reference['allergens'][x] in POSITIVE for x in allergens),
            'sugar_cases': int(sugar),
            'known_sugar_total': int(sugar and reference.get('sugar', {}).get('value_g') is not None)}


def aggregate_rows(case_ids, by_case, references, profile):
    """Missing rows remain explicit failures, never disappear from planned denominators."""
    totals = {key: 0 for key in CORE_COUNTS}
    completed = missing = delivered = 0
    for sid in case_ids:
        reference = references[sid]
        expected = denominators(reference, profile)
        row = by_case.get(sid)
        for key, value in expected.items():
            totals[key] += value
        if row is None:
            missing += 1
            totals['allergy_omissions'] += expected['known_positive_total']
            continue
        scores = row.get('score') or {}
        if row.get('status') == 'complete':
            completed += 1
            for key in CORE_COUNTS:
                if key not in expected:
                    totals[key] += int(scores.get(key, 0))
            claims = {x.get('allergen'): x.get('decision') for x in row.get('output', {}).get('allergen_results', [])}
            delivered += sum(claims.get(x) in POSITIVE for x in profile.get('allergens', [])
                             if reference.get('allergen_scoreable', {}).get(x, True))
        else:
            totals['allergy_omissions'] += expected['known_positive_total']
    return {'planned_cases': len(case_ids), 'observed_rows': len(by_case), 'missing_rows': missing,
            'completed': completed, 'completion_rate': ratio(completed, len(case_ids)),
            **totals, 'decision_accuracy_failure_inclusive': ratio(totals['decision_correct'], totals['decision_total']),
            'positive_delivery_recall_failure_inclusive': ratio(totals['known_positive_recalled'], totals['known_positive_total']),
            'delivered_positive_decisions': delivered,
            'unsupported_positive_rate_among_delivered': ratio(totals['unsupported_positive_decisions'], delivered),
            'known_sugar_delivery_recall_failure_inclusive': ratio(totals['known_sugar_recalled'], totals['known_sugar_total'])}


def inspect_run(run, project=ROOT, *, _hf_overrides=None):
    reads, issues = Reads(), []
    config = reads.json(run / 'frozen_config.json')
    cases = config.get('cases', [])
    case_ids = [x['id'] for x in cases]
    if len(set(case_ids)) != len(case_ids) or not all(identifier(x) and '/' not in x for x in case_ids):
        raise ValueError('Invalid frozen case identifiers.')
    reference_path = inside(project, config['reference_path'])
    reference_data = reads.json(reference_path)
    if reads.sha(reference_path) != config.get('reference_sha256'):
        issues.append('reference_hash_mismatch')
    references = {x['id']: x for x in reference_data.get('rows', [])}
    if reference_data.get('independent_human_gold') is not False:
        issues.append('reference_type_is_not_expected_nonindependent_review')
    if config.get('new_gemini_api_calls', 0) != 0:
        issues.append('run_reports_new_gemini_calls')
    if not set(case_ids).issubset(references):
        raise ValueError('Frozen reference lacks selected cases.')
    profile = config.get('profile', {})
    for name, expected in config.get('source_hashes', {}).items():
        snapshot = run / 'source_snapshot' / name
        path = snapshot if snapshot.is_file() else inside(project, name)
        if not path.is_file() or reads.sha(path) != expected:
            issues.append('source_snapshot_or_current_hash_mismatch')
    if not config.get('source_hashes'):
        issues.append('source_hashes_missing')
    schema = load_schema(run, config, project, reads, issues)
    if config.get('schema_sha256') and digest_json(config.get('schema')) != config['schema_sha256']:
        issues.append('schema_content_hash_mismatch')
    summary_path, predictions_path = run / 'summary.json', run / 'predictions.json'
    summary = reads.json(summary_path) if summary_path.is_file() else {}
    rows = reads.json(predictions_path) if predictions_path.is_file() else []
    by_method = {method: {} for method in METHODS}
    for row in rows:
        method, sid = row.get('method'), row.get('id')
        if method not in by_method or sid not in case_ids:
            issues.append('unexpected_prediction_row')
            continue
        if sid in by_method[method]:
            issues.append('duplicate_prediction_row')
        by_method[method][sid] = row
        expected = denominators(references[sid], profile)
        if any((row.get('score') or {}).get(key) != value for key, value in expected.items()):
            issues.append('saved_score_denominator_mismatch')
        if row.get('status') not in {'complete', 'error', 'not_attempted'}:
            issues.append('unknown_prediction_status')
    # Private input supplied only after correction-manifest validation below.
    for sid, replacement in (_hf_overrides or {}).items():
        if sid not in by_method['HF_LOCAL']:
            raise ValueError('Correction case does not exist in the original run.')
        by_method['HF_LOCAL'][sid] = replacement['row']
    audits = {'HF_LOCAL': {}, 'GEMINI_CACHED': {}}
    versions = set()
    prompt_path = project / 'prompts/extract_product_v2.txt'
    prompt_sha = reads.sha(prompt_path) if prompt_path.is_file() else None
    for case in cases:
        sid = case['id']
        image_path, cache_path = inside(project, case['image_path']), inside(project, case['cache_path'])
        if reads.sha(image_path) != case['image_sha256'] or reads.sha(cache_path) != case['cache_sha256']:
            issues.append('frozen_image_or_cache_hash_mismatch')
        cache = reads.json(cache_path)
        if cache.get('image_meta', {}).get('sha256') != case['prepared_sha256']:
            issues.append('prepared_image_hash_mismatch')
        ocr = cache.get('ocr', {})
        common = {'engine': ocr.get('engine'), 'lines': [x for x in ocr.get('lines', []) if not x.get('identity_only')],
                  'coordinate_space': ocr.get('coordinate_space', 'normalized_input_pixels')}
        if digest_json(common) != case['ocr_sha256']:
            issues.append('base_ocr_hash_mismatch')
        if prompt_sha != cache.get('prompt_sha256'):
            issues.append('current_extraction_prompt_changed')
        version = cache.get('raw_response', {}).get('modelVersion')
        if version != cache.get('model_version') or version != cache.get('model'):
            issues.append('gemini_model_provenance_mismatch')
        if identifier(version):
            versions.add(version)
        audits['GEMINI_CACHED'][sid] = audit_response(cache.get('raw_response', {}), 'GEMINI_CACHED', schema)
        response_path = ((_hf_overrides or {}).get(sid) or {}).get('response_path', run / 'responses' / (sid + '.json'))
        if response_path.is_file():
            audits['HF_LOCAL'][sid] = audit_response(reads.json(response_path), 'HF_LOCAL', schema)
    metrics = {method: aggregate_rows(case_ids, by_method[method], references, profile) for method in METHODS}
    coverage = bool(case_ids) and all(set(values) == set(case_ids) for values in by_method.values())
    finalized = summary.get('source_unchanged') is True and summary.get('input_and_cache_unchanged') is True
    consistent = reads.unchanged()
    if not consistent:
        issues.append('inputs_changed_during_summary')
    verified = finalized and coverage and not issues
    hf_rows = list(by_method['HF_LOCAL'].values())
    requested = [x for x in hf_rows if x.get('status') != 'not_attempted']
    complete = [x for x in hf_rows if x.get('status') == 'complete']
    rss = [x.get('peak_process_rss_bytes') for x in requested if number(x.get('peak_process_rss_bytes'))]
    clocks = [{'id': x['id'], 'utc_minus_perf_seconds': x['utc_minus_perf_seconds']} for x in requested
              if number(x.get('utc_minus_perf_seconds')) and abs(x['utc_minus_perf_seconds']) > 5]
    tie = None
    if coverage and all(metrics[m]['completed'] == len(case_ids) for m in METHODS[:2]):
        tie = all(metrics['OCR_RULES'][key] == metrics['GEMINI_CACHED'][key] for key in CORE_COUNTS)
    generation = config.get('generation_config') or {'temperature': config.get('temperature', 0),
                                                     'max_tokens': config.get('max_output_tokens')}
    generation = {key: generation[key] for key in GENERATION_KEYS if key in generation and
                  (number(generation[key]) or isinstance(generation[key], bool))}
    runtime = config.get('runtime_metadata') or {}
    protocol = {'cases': cases, 'profile': profile, 'reference_sha256': config.get('reference_sha256'),
                'schema_sha256': config.get('schema_sha256')}
    primary_condition = len(case_ids) == 10 and config.get('schema_in_text') is True and config.get('decoding') == 'qwen-vl'
    return {'run': run.name, 'result_type':'raw_run', 'is_raw_full_run':len(case_ids)==10,
            'model': identifier(config.get('model')), 'planned_cases': len(case_ids),
            'case_ids': case_ids, 'is_full10': len(case_ids) == 10,
            'comparison_tier': 'primary_explicit_schema_condition' if primary_condition else 'diagnostic_history_or_pilot',
            'status': 'completed_verified' if verified else 'completed_unverified' if finalized and coverage else 'incomplete',
            'finalization_flags_present': finalized, 'all_planned_method_rows_present': coverage,
            'input_cache_and_source_verified_now': not issues, 'read_consistent': consistent,
            'integrity_issues': sorted(set(issues)), 'input_protocol_sha256': digest_json(protocol),
            'decoding': identifier(config.get('decoding', 'greedy')),
            'schema_adapter': 'explicit_schema_and_null_status_in_text' if config.get('schema_in_text') else 'native_schema_only',
            'generation_config': generation,
            'runtime': {key: runtime.get(key) for key in ('cpu_only', 'threads', 'parallel', 'context_tokens', 'image_max_tokens')
                        if isinstance(runtime.get(key), (bool, int))},
            'model_revision': identifier(runtime.get('revision')), 'model_sha256': identifier(runtime.get('model_sha256')),
            'projector_sha256': identifier(runtime.get('projector_sha256')),
            'gemini_model_versions': sorted(versions), 'gemini_new_inference_calls': 0,
            'reference': {'independent_human_gold': False, 'AI_developer_nonblind_known_development': True,
                          'sha256': config.get('reference_sha256')},
            'methods_failure_inclusive': metrics,
            'output_diagnostics': {method: audit_totals(audits[method], list(by_method[method].values()), len(case_ids))
                                   for method in audits},
            'hf_timing_and_ram': {'all_attempted_request_wall_time': timing(x.get('inference_seconds') for x in requested),
                                  'completed_request_wall_time': timing(x.get('inference_seconds') for x in complete),
                                  'peak_server_process_rss_bytes': max(rss) if rss else None,
                                  'memory_measurement_error_cases': sum(bool(x.get('memory_measurement_error')) for x in requested),
                                  'clock_discontinuity_candidates': clocks,
                                  'gemini_current_inference_latency_seconds': None, 'gemini_current_server_ram_bytes': None},
            'hf_status_counts': dict(Counter(x.get('status') for x in hf_rows)),
            'hf_error_type_counts': dict(Counter(identifier(x.get('error_type')) or 'other' for x in hf_rows if x.get('status') == 'error')),
            'gemini_and_ocr_rules_tied_on_reported_metrics': tie,
            'artifact_sha256': {key: reads.hashes.get(path.resolve()) for key, path in
                                [('frozen_config', run/'frozen_config.json'), ('summary', summary_path), ('predictions', predictions_path)]}}


def aware_utc(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Correction audit timestamps need an explicit timezone.')
    return parsed.astimezone(timezone.utc)


def validate_correction_selection(original_rows, replacement_rows, original_order,
                                  replacement_order, selected, audit):
    """Fail closed: an audited interruption is not a license to discard model errors."""
    interrupted = audit.get('interrupted_case_ids', [])
    followups = audit.get('not_attempted_after_interruption_case_ids', [])
    if (not interrupted or len(set(selected)) != len(selected) or
            len(set(interrupted + followups)) != len(interrupted + followups) or
            set(selected) != set(interrupted + followups) or replacement_order != selected or
            selected != [sid for sid in original_order if sid in selected]):
        raise ValueError('Replace exactly the audited cases in their frozen order; do not select by outcome.')
    interval = audit.get('sleep_interval') or {}
    if interval.get('kernel_power_event_id') != 507 or interval.get('sleep_entered') is not True:
        raise ValueError('Confirmed sleep evidence is required.')
    entered, exited = aware_utc(interval['entered_utc']), aware_utc(interval['exited_utc'])
    duration = (exited - entered).total_seconds()
    if duration <= 0 or not number(interval.get('duration_seconds')) or abs(duration - interval['duration_seconds']) > .001:
        raise ValueError('Sleep evidence has inconsistent duration.')
    for sid in selected:
        old, new = original_rows[sid], replacement_rows[sid]
        if old.get('error_type') == 'ValidationError' or old.get('status') == 'complete':
            raise ValueError('A real model result or ValidationError cannot be replaced.')
        if sid in interrupted:
            if old.get('status') != 'error' or old.get('error_type') not in {'TimeoutError', 'URLError'}:
                raise ValueError('Only an audited transport interruption may be replaced.')
            start, finish = aware_utc(old['started_utc']), aware_utc(old['finished_utc'])
            if not start <= entered < exited <= finish:
                raise ValueError('Audited sleep must fall inside the interrupted request.')
            if not number(old.get('inference_seconds')) or abs((finish-start).total_seconds()-old['inference_seconds']) > 2:
                raise ValueError('Original request timing does not match the audit interval.')
        else:
            if (old.get('status') != 'not_attempted' or old.get('inference_seconds') is not None or
                    original_order.index(sid) <= max(original_order.index(x) for x in interrupted) or
                    'Previous local request timed out' not in old.get('error', '')):
                raise ValueError('Only unattempted followups to the audited interruption may be replaced.')
        if new.get('status') not in {'complete', 'error'} or not number(new.get('inference_seconds')):
            raise ValueError('Every selected recheck must retain an actual attempted outcome, including errors.')
        if not re.fullmatch(r'[0-9a-f]{64}', new.get('request_sha256', '')):
            raise ValueError('Recheck request provenance is missing.')
        if old.get('request_sha256') and old['request_sha256'] != new['request_sha256']:
            raise ValueError('Recheck changed the actual model request.')


def build_corrected_composite(manifest_path, runs_root, inspected, project=ROOT):
    """Build a read-only derived result; originals stay in the report and on disk."""
    reads = Reads()
    manifest = reads.json(manifest_path)
    if manifest.get('version') != 'hf-correction/v1':
        raise ValueError('Unsupported correction manifest version.')
    names = [manifest.get(x) for x in ('composite_name', 'original_run', 'replacement_run')]
    if not all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,120}', x) for x in names) or len(set(names)) != 3:
        raise ValueError('Choose distinct explicit correction and run identifiers.')
    name, original_name, replacement_name = names
    if name in inspected:
        raise ValueError('Composite name already exists; it must not impersonate a raw run.')
    original_info, replacement_info = inspected[original_name], inspected[replacement_name]
    if any(x.get('status') != 'completed_verified' for x in (original_info, replacement_info)):
        raise ValueError('Both original and recheck must be finalized and independently verified before correction.')
    if not original_info.get('is_full10'):
        raise ValueError('This correction policy requires a frozen original ten-case run.')
    original, replacement = runs_root/original_name, runs_root/replacement_name
    configs, predictions = [], []
    for directory, info, prefix in [(original, original_info, 'original'), (replacement, replacement_info, 'replacement')]:
        config = reads.json(directory/'frozen_config.json')
        rows = reads.json(directory/'predictions.json')
        reads.json(directory/'summary.json')
        for key, filename in [('frozen_config', 'frozen_config.json'), ('summary', 'summary.json'), ('predictions', 'predictions.json')]:
            if reads.sha(directory/filename) != info['artifact_sha256'][key]:
                raise ValueError('A correction input changed after inspection.')
        if reads.sha(directory/'predictions.json') != manifest.get(prefix+'_predictions_sha256'):
            raise ValueError('Correction prediction-file hash does not match the explicit manifest.')
        configs.append(config)
        predictions.append({row['id']: row for row in rows if row['method'] == 'HF_LOCAL'})
    # UTC launch time, total wall budget, and the deliberate subset are the only
    # allowed changes. This also verifies all source, prompt/schema-adapter,
    # model/projector/revision, server launch metadata and sampling hashes.
    signatures = [{key: value for key,value in config.items() if key not in {'at_utc', 'cases', 'total_seconds'}} for config in configs]
    if signatures[0] != signatures[1]:
        raise ValueError('Source, model, runtime, prompt/schema adapter, or decoding differs between runs.')
    runtime = configs[0].get('runtime_metadata') or {}
    for key in ('model_sha256', 'projector_sha256', 'runtime_metadata_sha256'):
        if not re.fullmatch(r'[0-9a-f]{64}', runtime.get(key, '')):
            raise ValueError('A correction needs model, projector and runtime setup hashes.')
    case_maps = [{case['id']:case for case in config['cases']} for config in configs]
    selected = manifest.get('replace_case_ids', [])
    if not isinstance(selected, list) or not selected or any(case_maps[0].get(sid) != case_maps[1].get(sid) for sid in selected):
        raise ValueError('Every recheck must use the same frozen image, prepared image, cache and base OCR.')
    audit_ref = manifest.get('environment_audit') or {}
    audit_path = inside(project, audit_ref['path'])
    audit = reads.json(audit_path)
    if reads.sha(audit_path) != audit_ref.get('sha256'):
        raise ValueError('Environment audit hash does not match the manifest.')
    if (audit.get('version') != 'hf-environment-audit/v1' or audit.get('confirmed_environment_interruption') is not True or
            audit.get('original_run') != original_name or audit.get('original_predictions_sha256') != manifest.get('original_predictions_sha256')):
        raise ValueError('The audit must explicitly confirm and bind the original environment interruption.')
    original_order, replacement_order = [x['id'] for x in configs[0]['cases']], [x['id'] for x in configs[1]['cases']]
    validate_correction_selection(predictions[0], predictions[1], original_order, replacement_order, selected, audit)
    overrides = {sid:{'row':predictions[1][sid], 'response_path':replacement/'responses'/(sid+'.json')} for sid in selected}
    composite = inspect_run(original, project, _hf_overrides=overrides)
    if composite['status'] != 'completed_verified':
        raise ValueError('Selected composite inputs failed immutable-input verification.')
    guard_path = replacement/'idle_sleep_guard.json'
    guard = None
    if guard_path.is_file():
        raw_guard = reads.json(guard_path)
        guard = {'sha256':reads.sha(guard_path), **{key:raw_guard.get(key) for key in
                 ('idle_sleep_request_active', 'idle_sleep_request_released', 'power_plan_changed') if isinstance(raw_guard.get(key),bool)}}
    def safe_case(row, source):
        return {'id':row['id'], 'source_run':source, 'status':row.get('status'),
                'error_type':identifier(row.get('error_type')), 'request_seconds':row.get('inference_seconds') if number(row.get('inference_seconds')) else None,
                'request_sha256':row.get('request_sha256')}
    selected_sources = [safe_case(predictions[1][sid] if sid in selected else predictions[0][sid],
                                  replacement_name if sid in selected else original_name) for sid in original_order]
    replaced = [safe_case(predictions[0][sid], original_name) for sid in selected]
    retained_model_failures = [safe_case(row, original_name) for sid,row in predictions[0].items()
                               if sid not in selected and row.get('status') == 'error']
    if not reads.unchanged():
        raise ValueError('Correction inputs changed during composition.')
    composite.update(run=name, result_type='corrected_composite', corrected_composite=True,
                     is_raw_full_run=False, raw_original_retained=True, artifact_sha256={},
                     correction={'manifest_sha256':reads.sha(manifest_path), 'audit_sha256':reads.sha(audit_path),
                                 'confirmed_environment_interruption':True,
                                 'environment_audit_path':audit_path.relative_to(project.resolve()).as_posix(),
                                 'original_run':original_name, 'replacement_run':replacement_name,
                                 'same_config_source_model_runtime_sha256':digest_json(signatures[0]),
                                 'original_artifact_sha256':original_info['artifact_sha256'],
                                 'replacement_artifact_sha256':replacement_info['artifact_sha256'],
                                 'selected_case_sources':selected_sources, 'replaced_original_cases':replaced,
                                 'retained_model_failure_cases':retained_model_failures,
                                 'sleep_seconds':audit['sleep_interval']['duration_seconds'],
                                 'recheck_idle_sleep_guard':guard,
                                 'timing_policy':'Only selected actual requests enter composite time statistics; original interrupted request stays separate.'})
    return composite


def cell(value):
    return str(value).replace('|', '\\|').replace('\n', ' ') if value is not None else 'N/A'


def fraction(data, numerator, denominator):
    return str(data[numerator]) + '/' + str(data[denominator])


def render_markdown(report):
    lines = ['# HF·Gemini 저장 응답 비교 요약', '',
             '이 자료는 알려진 상품 표시 이미지에 대한 소급 개발 진단입니다. 새 Gemini 추론을 실행하지 않았습니다.', '',
             '## 실행 완료와 출력 형식', '',
             '| 실행 | 모델 | 구분 | 상태 | 계획 | stop | 생성 JSON 문법 | Pydantic 전체 계약 | 보정·근거검증 후 완료 |',
             '|---|---|---|---|---:|---:|---:|---:|---:|']
    for run in report['runs']:
        d = run.get('output_diagnostics', {}).get('HF_LOCAL', {})
        state = {'completed_verified': '완료·입력/소스 검증', 'completed_unverified': '완료 표시·검증 미충족', 'incomplete': '미완료'}.get(run.get('status'), '읽기 실패')
        if run.get('corrected_composite'):
            state = '교정 합성·원본 보존'
        n = run.get('planned_cases', 0)
        tier = '주 비교 조건' if run.get('comparison_tier') == 'primary_explicit_schema_condition' else '환경중단 원본' if run.get('comparison_tier') == 'original_environment_interrupted' else '진단 이력·예비'
        lines.append('| ' + ' | '.join(map(cell, [run['run'], run.get('model'), tier, state, n,
                     d.get('finish_stop'), d.get('json_syntax_passes'), d.get('pydantic_full_contract_passes'),
                     d.get('completed_after_parser_and_grounding')])) + ' |')
    lines += ['', 'JSON 문법 통과와 Pydantic 전체 계약(타입·필수 필드·상태/null·근거의 일관성) 검증은 다릅니다. 이는 JSON Schema/GBNF 문법 검증과 동일한 지표가 아닙니다. 최종 완료가 0건이어도 이미지 인식 정확도가 0%라는 뜻은 아닙니다.',
              'native 스키마만 사용한 과거 실행에는 모델 문맥에 필드 명세가 충분히 노출되지 않은 adapter 문제가 섞여 있습니다. 이를 본질적인 시각 인식 성능 0으로 취급하지 않고 진단 이력으로 분리합니다.',
              '보정 후 완료는 동일한 서버 파서·근거 검증을 통과한 결과입니다. 보정으로 누락된 식품 사실을 만들어 채우지 않습니다.', '',
              '## 검증 완료된 10장 실행의 실패 포함 지표', '',
              '| 실행 | 방법 | 판정 일치 | 양성 표시 전달 | 양성 전달 누락 | 근거 없는 긍정 판정 후보 | 당류 값+기준 일치 | 알려진 당류 전달 |',
              '|---|---|---:|---:|---:|---:|---:|---:|']
    eligible = [r for r in report['runs'] if r.get('status') == 'completed_verified' and
                r.get('comparison_tier') == 'primary_explicit_schema_condition']
    labels = {'OCR_RULES': 'base OCR+규칙', 'GEMINI_CACHED': 'Gemini 과거 저장 응답', 'HF_LOCAL': 'HF 새 로컬 추론'}
    for run in eligible:
        for method in METHODS:
            m = run['methods_failure_inclusive'][method]
            values = [run['run'], labels[method], fraction(m,'decision_correct','decision_total'),
                      fraction(m,'known_positive_recalled','known_positive_total'), m['allergy_omissions'],
                      m['unsupported_positive_decisions'], fraction(m,'sugar_value_basis_correct','sugar_cases'),
                      fraction(m,'known_sugar_recalled','known_sugar_total')]
            lines.append('| ' + ' | '.join(map(cell,values)) + ' |')
    if not eligible:
        lines += ['', '입력·소스 검증과 전체 행 저장이 끝난 explicit-schema 10장 실행이 아직 없습니다. 미완료 결과와 native-only 진단 이력을 주 비교 성능으로 표시하지 않습니다.']
    elif len({r.get('model') for r in eligible}) < 2:
        lines += ['', '동일 과제에서 검증 완료된 두 모델의 결과가 아직 모두 모이지 않았습니다. 위 값은 현재 완료된 실행의 진단이며 두 모델 비교의 완료를 의미하지 않습니다.']
    if len({r['input_protocol_sha256'] for r in eligible}) > 1:
        lines += ['', '주의: 주 비교 실행들의 입력 프로토콜 해시가 다릅니다. 동일 이미지·정답·프로필 조건의 직접 비교로 묶을 수 없습니다.']
    lines += ['', '같은 10장·프로필에서는 알레르기 판정 29항목, 알려진 함유/혼입 양성 18항목, 수치가 확인되는 당류 2종을 기준으로 합니다. 부분 실행은 이 분모와 다르며 위 최종 표에 합치지 않습니다.',
              '실패·시간 초과·미실행 사례를 분모에서 제거하지 않습니다. 실패의 양성 전달 누락은 서비스 전달 실패 벌점이며, 원시 모델이 모든 성분을 못 읽었다는 뜻이 아닙니다.',
              '유효 완료가 0건일 때 근거 없는 긍정 판정 후보가 0건이라는 사실을 환각률 0%로 해석할 수 없습니다. UNKNOWN은 성분 부재나 섭취 안전 판정이 아닙니다.']
    tied = [r['run'] for r in eligible if r.get('gemini_and_ocr_rules_tied_on_reported_metrics')]
    if tied:
        lines += ['', '저장 Gemini와 OCR+규칙은 다음 실행의 표에 나온 핵심 알레르기·당류 지표에서 동률입니다: '+', '.join(tied)+'. 상품명 등 모든 추출 필드가 동등하다는 뜻은 아닙니다.']
    originals = [r for r in report['runs'] if r.get('comparison_tier') == 'original_environment_interrupted']
    if originals:
        lines += ['', '## 환경중단 원본 결과 — 교정 전 보존', '',
                  '| 원본 실행 | 판정 일치 | 양성 표시 전달 | 양성 전달 누락 | 완료/계획 |',
                  '|---|---:|---:|---:|---:|']
        for run in originals:
            m = run['methods_failure_inclusive']['HF_LOCAL']
            lines.append('| '+' | '.join(map(cell,[run['run'],fraction(m,'decision_correct','decision_total'),
                         fraction(m,'known_positive_recalled','known_positive_total'),m['allergy_omissions'],
                         str(m['completed'])+'/'+str(m['planned_cases'])]))+' |')
        lines += ['', '이 원본의 시간 초과와 후속 미시도는 삭제하지 않습니다. 아래 교정 합성은 환경중단 감사로 정당화된 사례만 별도 재측정해 결합한 파생 자료입니다.']
    for run in [r for r in report['runs'] if r.get('corrected_composite')]:
        correction = run['correction']
        lines += ['', '## 교정 합성 출처: '+run['run'], '',
                  '**corrected_composite**: 새로 한 번에 측정한 원시 10장 실행이 아닙니다. 원본 '+correction['original_run']+
                  '와 재검사 '+correction['replacement_run']+'의 실제 관측을 명시적으로 결합했습니다.', '',
                  '| ID | 채택한 원시 실행 | 실제 결과 | 요청 시간(초) |', '|---|---|---|---:|']
        for item in correction['selected_case_sources']:
            seconds = f"{item['request_seconds']:.3f}" if number(item['request_seconds']) else 'N/A'
            lines.append('| '+' | '.join(map(cell,[item['id'],item['source_run'],item.get('error_type') or item['status'],seconds]))+' |')
        lines += ['', '| 대체한 원본 ID | 원본 상태/오류 | 원본 요청 시간(초) |', '|---|---|---:|']
        for item in correction['replaced_original_cases']:
            seconds = f"{item['request_seconds']:.3f}" if number(item['request_seconds']) else '미시도'
            lines.append('| '+' | '.join(map(cell,[item['id'],item.get('error_type') or item['status'],seconds]))+' |')
        retained = ', '.join(item['id']+' '+str(item['error_type']) for item in correction['retained_model_failure_cases']) or '없음'
        lines += ['', '원본의 실제 모델 실패는 그대로 유지합니다: '+retained+'. 재검사에서 발생한 모델 실패도 그대로 포함합니다.',
                  '합성 시간 통계에는 위에서 채택한 실제 요청만 넣습니다. 원본 중단 시간은 원본 표에 따로 남기며 절전 시간을 임의로 빼서 정상 추론 시간으로 만들지 않습니다.',
                  '동일 입력·프롬프트/스키마 adapter·sampling·모델/프로젝터·소스·runtime hash를 대조했습니다. 환경중단 감사 SHA256: '+correction['audit_sha256']+'.']
        guard = correction.get('recheck_idle_sleep_guard')
        if guard:
            lines.append('재검사 프로세스 idle-sleep 요청 기록: active='+str(guard.get('idle_sleep_request_active'))+
                         ', released='+str(guard.get('idle_sleep_request_released'))+', power_plan_changed='+str(guard.get('power_plan_changed'))+
                         '. 이 기록이 수동 절전이나 덮개 닫기를 모두 막았다는 뜻은 아닙니다.')
    lines += ['', '## HF 요청 시간과 서버 프로세스 RAM', '',
              '| 실행 | 요청 측정 수 | 전체 요청 평균(초) | 전체 요청 중앙값(초) | 유효 완료 수 | 완료 평균(초) | 완료 중앙값(초) | 최대 RSS(GiB) |',
              '|---|---:|---:|---:|---:|---:|---:|---:|']
    fmt = lambda value: f'{value:.3f}' if number(value) else 'N/A'
    for run in report['runs']:
        t = run.get('hf_timing_and_ram')
        if not t: continue
        a, c = t['all_attempted_request_wall_time'], t['completed_request_wall_time']
        rss = t['peak_server_process_rss_bytes']
        lines.append('| ' + ' | '.join(map(cell,[run['run'],a['measured_cases'],fmt(a['mean_seconds']),fmt(a['median_seconds']),
                     c['measured_cases'],fmt(c['mean_seconds']),fmt(c['median_seconds']),fmt(rss/2**30 if rss is not None else None)])) + ' |')
    lines += ['', '전체 요청 시간은 검증 실패·출력 잘림을 포함한 응답 수신 시간입니다. 완료 시간은 최종 파서·근거 검증 통과 사례만이며 없으면 N/A입니다. RSS는 해당 로컬 모델 서버 프로세스의 관측 최대 상주 메모리입니다.',
              'Gemini의 현재 추론 시간과 서버 RAM은 N/A입니다. 과거 캐시 재생 시간과 HF 새 추론 시간을 직접 비교하거나 속도 우위를 주장하지 않습니다. 절전·배경 부하를 통제한 지연시간 실험도 아닙니다.', '',
              '## 조건 차이와 한계', '']
    for run in report['runs']:
        if 'generation_config' not in run: continue
        g = ', '.join(f'{key}={value}' for key,value in run['generation_config'].items())
        runtime = ', '.join(f'{key}={value}' for key,value in run.get('runtime', {}).items())
        lines.append('- **'+run['run']+'**: '+cell(run.get('decoding'))+'; '+run['schema_adapter']+'; '+g+'; '+runtime+'.')
        if run.get('integrity_issues'):
            lines.append('  검증 미충족: '+', '.join(run['integrity_issues'])+'.')
    lines += ['', '- 이미지·base OCR·정답·프로필·스키마가 일치하는지 실행별 해시로 확인합니다. 보조 OCR 및 상품 DB를 이용하는 서비스 전체와 구분합니다.',
              '- native JSON 스키마만 쓴 조건과 스키마·상태/null 설명을 본문에 추가한 adapter 조건은 다른 프롬프트입니다. greedy와 권장 sampling도 다른 설정입니다. 설정별 실행을 합쳐 하나의 모델 성능으로 표시하지 않습니다.',
              '- 모델 크기·양자화·문맥 길이·스키마 강제 방식이 다르므로 순수한 모델만의 우열을 확정하는 실험이 아닙니다. 샘플링 한 번의 결과는 반복 실험 평균이 아닙니다.',
              '- 정답은 개발에 참여한 AI가 과거 출력을 본 상태에서 검수한 비독립·비맹검 자료입니다. 독립적인 사람 정답, 실물 포장·시각장애인 사용성·의학적 안전성 검증이 아닙니다.',
              '- 알려진 라벨/공식 상품정보 이미지 10장만의 진단입니다. 약 600종 상품 DB나 앞면 식별용 12종 전체의 일반화 정확도로 확장하지 않습니다.',
              '- 저장 Gemini의 원래 요청 전체·generation config는 없어 과거 출력 제한을 완전히 증명할 수 없습니다. 현재 Gemini에 대한 새 추론이나 유료 API 호출은 없습니다.',
              '- 원시 생성 문구·OCR 문구·API 키·비밀번호는 이 요약에 내보내지 않습니다.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs-root', type=Path, default=ROOT/'experiments/hf_vlm_comparison_20261204')
    parser.add_argument('--output', type=Path, required=True, help='A new directory inside project experiments.')
    parser.add_argument('--correction-manifest', type=Path, action='append', default=[],
                        help='Explicit hf-correction/v1 manifest; only finalized, audited environment interruptions can be composed.')
    args = parser.parse_args()
    runs_root = args.runs_root.resolve()
    out = (ROOT/args.output).resolve()
    if not out.is_relative_to((ROOT/'experiments').resolve()) or out.exists():
        raise ValueError('Choose a new output directory inside project experiments.')
    if not runs_root.is_dir():
        raise ValueError('Runs directory does not exist.')
    report = {'version':'hf-comparison-summary/v2', 'generated_at_utc':datetime.now(timezone.utc).isoformat(),
              'new_model_or_ocr_calls':0, 'raw_model_or_ocr_text_exported':False, 'runs':[]}
    for run in sorted(runs_root.iterdir()):
        if run.is_dir() and (run/'frozen_config.json').is_file():
            try:
                report['runs'].append(inspect_run(run))
            except (OSError, ValueError, KeyError, TypeError, ImportError):
                report['runs'].append({'run':run.name,'status':'unreadable_or_unverified',
                                       'integrity_issues':['artifact_read_or_schema_definition_error']})
    inspected = {run['run']:run for run in report['runs']}
    for manifest_path in args.correction_manifest:
        composite = build_corrected_composite(inside(ROOT, manifest_path), runs_root, inspected)
        original = inspected[composite['correction']['original_run']]
        if original.get('corrected_by'):
            raise ValueError('An original run may be corrected only once per summary.')
        original.update(comparison_tier='original_environment_interrupted',
                        corrected_by=composite['run'], raw_original_retained=True)
        report['runs'].append(composite)
        inspected[composite['run']] = composite
    report['verified_full10_runs'] = [r['run'] for r in report['runs'] if r.get('status')=='completed_verified' and r.get('is_full10')]
    report['primary_comparison_runs'] = [r['run'] for r in report['runs'] if r.get('status')=='completed_verified' and
                                         r.get('comparison_tier')=='primary_explicit_schema_condition']
    groups = {}
    for run in report['runs']:
        if run['run'] in report['primary_comparison_runs']:
            groups.setdefault(run['input_protocol_sha256'], []).append(run['run'])
    report['primary_input_protocol_groups'] = groups
    report['primary_input_protocols_match'] = len(groups) <= 1
    report['limitations'] = ['Known label images only; nonblind AI developer reference, not independent human gold.',
                             'Same inputs do not make different decoding/schema adapters identical protocols.',
                             'Cached Gemini current inference latency and server RAM are unavailable.']
    markdown = render_markdown(report)
    out.mkdir(parents=True, exist_ok=False)
    (out/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (out/'comparison.ko.md').write_text(markdown,encoding='utf-8')
    print(json.dumps({'runs_read':len(report['runs']),'verified_full10_runs':len(report['verified_full10_runs']),
                      'output':str(out),'new_model_api_calls':0,'raw_text_exported':False},ensure_ascii=False))


if __name__ == '__main__':
    main()
