"""Download pinned public CPU-comparison artifacts without installing packages.

Only official Hugging Face Qwen weights and ggml-org release binaries are used.
This prepares files and probes --version/--help; it never starts an inference
server, calls a provider, or changes the production service environment.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.local/model_comparison'
REVISION = '52d6c8ffea26cc873ac5ad116f8631268d7eb503'
REPOSITORY = 'Qwen/Qwen3-VL-2B-Instruct-GGUF'
MODEL_FILES = (
    ('Qwen3VL-2B-Instruct-Q4_K_M.gguf', 1107409952, '089d75c52f4b7ffc56ba998ffc50aae89fcafc755f9e7208aacca281dca6c2ae'),
    ('mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf', 445053216, 'f9a68fabba69c3b81e153367b2c7521030b0fa8bb0de400c9599c8e6725f9c82'),
)
SMALL_REPOSITORY = 'ggml-org/Qwen3.5-0.8B-GGUF'
SMALL_REVISION = '1c0b5292de5ccd62235595d1557c0d70d46c3d9d'
SMALL_FILES = (
    ('Qwen3.5-0.8B-Q8_0.gguf', 833590240, '49738991d8d1441056f9048043a518bf61ff8c83bb51eed9b621358f7797da30'),
    ('mmproj-Qwen3.5-0.8B-Q8_0.gguf', 115923616, '6c956be1be0cedf25f0c0452c0ec3d084608a5207ffca064f28ced88ace4d84d'),
)
RUNTIME_TAG = 'b12774'
RUNTIME_NAME = 'llama-b12774-bin-win-cpu-x64.zip'
RUNTIME_SIZE = 25288075
RUNTIME_SHA = '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836'
AGENT = 'EYES-local-model-comparison-setup/1'
RANGE_CHUNK_BYTES = 32 * 1024 * 1024


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(path: Path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def save(path: Path, value):
    if not path.resolve().is_relative_to(BASE.resolve()):
        raise ValueError('Comparison metadata must stay in the isolated directory.')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def allowed_url(url):
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'https' and not parsed.username and not parsed.password and (
        host in {'huggingface.co', 'github.com', 'api.github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}
        or host.endswith('.hf.co') or host.endswith('.huggingface.co') or host.endswith('.xethub.hf.co'))


class OfficialRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        if not allowed_url(newurl):
            raise ValueError('Unexpected download redirect host.')
        return super().redirect_request(request, fp, code, message, headers, newurl)


OPENER = urllib.request.build_opener(OfficialRedirects)


def public_json(url):
    if not allowed_url(url):
        raise ValueError('Only official public download metadata is allowed.')
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept': 'application/vnd.github+json'})
    with OPENER.open(request, timeout=45) as response:
        return json.load(response)


def download(url, target: Path, size: int, expected_sha: str, *, status_file: Path | None = None):
    status_file = status_file or BASE / 'setup_status.json'
    if not allowed_url(url) or not target.resolve().is_relative_to(BASE.resolve()):
        raise ValueError('Unsafe download source or destination.')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.stat().st_size != size or sha(target) != expected_sha:
            raise ValueError('Existing isolated artifact differs from its pinned digest: ' + target.name)
        print(json.dumps({'event': 'verified_existing', 'file': target.name, 'bytes': size}), flush=True)
        return {'path': str(target), 'bytes': size, 'sha256': expected_sha, 'url': url, 'reused': True}
    partial = target.with_name(target.name + '.part')
    for attempt in range(1, 4):
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > size:
            raise ValueError('Partial file exceeds its pinned size: ' + target.name)
        if offset == size:
            break
        headers = {'User-Agent': AGENT, 'Accept-Encoding': 'identity'}
        if offset:
            headers['Range'] = f'bytes={offset}-'
        last_report = time.monotonic()
        print(json.dumps({'event': 'download_start', 'file': target.name, 'offset': offset, 'total': size, 'attempt': attempt}), flush=True)
        try:
            with OPENER.open(urllib.request.Request(url, headers=headers), timeout=60) as response:
                status = response.status
                if offset and status == 206:
                    if not response.headers.get('Content-Range', '').startswith(f'bytes {offset}-'):
                        raise ValueError('Download range does not match the partial file.')
                elif status == 200:
                    offset = 0
                elif status != 206:
                    raise ValueError('Unexpected download response status.')
                with partial.open('ab' if offset else 'wb') as stream:
                    written = offset
                    while chunk := response.read(1024 * 1024):
                        written += len(chunk)
                        if written > size:
                            raise ValueError('Download exceeds its pinned byte count.')
                        stream.write(chunk)
                        if time.monotonic() - last_report >= 8:
                            progress = {'at_utc': utc(), 'event': 'download_progress', 'file': target.name, 'bytes': written, 'total': size, 'percent': round(written / size * 100, 1)}
                            save(status_file, progress)
                            print(json.dumps(progress), flush=True)
                            last_report = time.monotonic()
            if partial.stat().st_size == size:
                break
        except urllib.error.HTTPError as error:
            if error.code in {403, 429}:
                save(status_file, {'at_utc': utc(), 'event': 'download_paused', 'http_status': error.code,
                     'file': target.name, 'retry_after': error.headers.get('Retry-After'), 'partials_preserved': True})
                raise DownloadThrottled(f'Public download paused after HTTP {error.code}; no alternate host or token will be used.') from None
            if attempt == 3:
                raise
            time.sleep(attempt)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            print(json.dumps({'event': 'download_retry', 'file': target.name, 'attempt': attempt, 'type': type(error).__name__}), flush=True)
            if attempt == 3:
                raise
            time.sleep(1)
    if partial.stat().st_size != size or sha(partial) != expected_sha:
        raise ValueError('Downloaded artifact failed pinned size/SHA-256 validation: ' + target.name)
    partial.replace(target)
    print(json.dumps({'event': 'verified_download', 'file': target.name, 'bytes': size, 'sha256': expected_sha}), flush=True)
    return {'path': str(target), 'bytes': size, 'sha256': expected_sha, 'url': url, 'reused': False}


class DownloadThrottled(RuntimeError):
    pass


def ranged_download(url, target: Path, size: int, expected_sha: str, *, status_file: Path | None = None):
    """At most four public-CDN connections, exact ranges, resumable local pieces."""
    status_file = status_file or BASE / 'setup_status.json'
    if target.exists():
        return download(url, target, size, expected_sha, status_file=status_file)
    if not allowed_url(url) or not target.resolve().is_relative_to(BASE.resolve()):
        raise ValueError('Unsafe ranged download source or destination.')
    try:
        request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept-Encoding': 'identity', 'Range': 'bytes=0-0'})
        with OPENER.open(request, timeout=45) as response:
            range_ok = response.status == 206 and response.headers.get('Content-Range') == f'bytes 0-0/{size}' and response.read(2) == b'G'
    except urllib.error.HTTPError as error:
        if error.code in {403, 429}:
            save(status_file, {'at_utc': utc(), 'event': 'download_paused', 'http_status': error.code,
                 'file': target.name, 'retry_after': error.headers.get('Retry-After'), 'partials_preserved': True})
            raise DownloadThrottled(f'Public file download paused after HTTP {error.code}; no alternate host or token will be used.') from None
        raise
    if not range_ok:
        print(json.dumps({'event': 'range_not_supported_use_single_connection', 'file': target.name}), flush=True)
        return download(url, target, size, expected_sha, status_file=status_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    pieces = target.with_name(target.name + '.parts')
    pieces.mkdir(parents=True, exist_ok=True)
    chunk_size = RANGE_CHUNK_BYTES
    ranges = [(start, min(size - 1, start + chunk_size - 1)) for start in range(0, size, chunk_size)]
    frozen = {'url': url, 'bytes': size, 'sha256': expected_sha, 'chunk_bytes': chunk_size, 'max_connections': 4}
    manifest = pieces / 'manifest.json'
    if manifest.exists() and json.loads(manifest.read_text(encoding='utf-8')) != frozen:
        raise ValueError('Existing range pieces belong to different pinned input.')
    save(manifest, frozen)
    partial = target.with_name(target.name + '.part')
    # Reuse the already downloaded contiguous prefix without another request.
    if partial.exists():
        available = partial.stat().st_size
        if available > size:
            raise ValueError('Existing contiguous partial exceeds the pinned input size.')
        with partial.open('rb') as source:
            for number, (start, end) in enumerate(ranges):
                length = min(end - start + 1, max(0, available - start))
                if not length:
                    break
                target_piece = pieces / (f'{number:04d}.bin' if length == end - start + 1 else f'{number:04d}.bin.part')
                if not target_piece.exists():
                    with target_piece.open('wb') as output:
                        remaining = length
                        while remaining:
                            data = source.read(min(1024 * 1024, remaining))
                            if not data:
                                raise ValueError('Partial input ended before its recorded size.')
                            output.write(data)
                            remaining -= len(data)
                source.seek(start + length)
    lock, stop = threading.Lock(), threading.Event()
    primary_failure = [None]
    counts = {}
    for number, (start, end) in enumerate(ranges):
        full, pending = pieces / f'{number:04d}.bin', pieces / f'{number:04d}.bin.part'
        counts[number] = (full if full.exists() else pending).stat().st_size if full.exists() or pending.exists() else 0
        if counts[number] > end - start + 1:
            raise ValueError('Range piece exceeds its exact byte count.')
    report_time = [time.monotonic()]

    def progress(number, value, force=False):
        with lock:
            counts[number] = value
            if stop.is_set():
                return
            if force or time.monotonic() - report_time[0] >= 8:
                total = sum(counts.values())
                record = {'at_utc': utc(), 'event': 'range_download_progress', 'file': target.name, 'bytes': total,
                          'total': size, 'percent': round(total / size * 100, 1), 'max_connections': 4}
                save(status_file, record)
                print(json.dumps(record), flush=True)
                report_time[0] = time.monotonic()

    def fetch(number, start, end):
        full, pending = pieces / f'{number:04d}.bin', pieces / f'{number:04d}.bin.part'
        expected = end - start + 1
        if full.exists():
            if full.stat().st_size != expected:
                raise ValueError('Completed range piece has an unexpected size.')
            return
        for attempt in range(1, 4):
            if stop.is_set():
                raise RuntimeError('Range cohort stopped; partials preserved.')
            offset = pending.stat().st_size if pending.exists() else 0
            if offset == expected:
                pending.replace(full)
                return
            request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Accept-Encoding': 'identity', 'Range': f'bytes={start + offset}-{end}'})
            try:
                with OPENER.open(request, timeout=60) as response:
                    if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start + offset}-{end}/{size}':
                        raise ValueError('CDN did not honor the exact requested range.')
                    with pending.open('ab' if offset else 'wb') as output:
                        done = offset
                        while data := response.read(1024 * 1024):
                            if stop.is_set():
                                raise RuntimeError('Range cohort stopped; partials preserved.')
                            done += len(data)
                            if done > expected:
                                raise ValueError('CDN response exceeded its range.')
                            output.write(data)
                            progress(number, done)
                if pending.stat().st_size != expected:
                    raise OSError('Range response ended early.')
                pending.replace(full)
                progress(number, expected)
                return
            except urllib.error.HTTPError as error:
                if error.code in {403, 429}:
                    with lock:
                        if primary_failure[0] is None:
                            primary_failure[0] = DownloadThrottled(f'Public download paused after HTTP {error.code}; no further queued requests.')
                            save(status_file, {'at_utc': utc(), 'event': 'download_paused', 'http_status': error.code,
                                 'file': target.name, 'retry_after': error.headers.get('Retry-After'), 'partials_preserved': True})
                        stop.set()
                    raise primary_failure[0] from None
                if attempt == 3:
                    stop.set()
                    raise
                time.sleep(attempt)
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt == 3:
                    stop.set()
                    raise
                time.sleep(attempt)
        raise RuntimeError('Range download exhausted its bounded retries.')

    print(json.dumps({'event': 'range_download_start', 'file': target.name, 'chunks': len(ranges), 'max_connections': 4,
                      'reused_prefix_bytes': sum(counts.values())}), flush=True)
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix='public-gguf-download') as executor:
        futures = [executor.submit(fetch, number, start, end) for number, (start, end) in enumerate(ranges)]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as error:
                stop.set()
                for queued in futures:
                    queued.cancel()
                raise (primary_failure[0] or error) from None
    merged = target.with_name(target.name + '.merging')
    digest = hashlib.sha256()
    with merged.open('wb') as output:
        for number in range(len(ranges)):
            with (pieces / f'{number:04d}.bin').open('rb') as source:
                for data in iter(lambda: source.read(4 * 1024 * 1024), b''):
                    digest.update(data)
                    output.write(data)
    if merged.stat().st_size != size or digest.hexdigest() != expected_sha:
        raise ValueError('Merged GGUF failed its full pinned SHA-256 verification.')
    merged.replace(target)
    if partial.exists():
        partial.unlink()
    # Only the validated artifact's own resumable pieces are removed.
    resolved = pieces.resolve()
    if not resolved.is_relative_to(BASE.resolve()) or resolved.name != target.name + '.parts':
        raise ValueError('Refusing to clean a range directory outside the comparison workspace.')
    shutil.rmtree(resolved)
    print(json.dumps({'event': 'verified_download', 'file': target.name, 'bytes': size, 'sha256': expected_sha, 'range_connections': 4}), flush=True)
    return {'path': str(target), 'bytes': size, 'sha256': expected_sha, 'url': url, 'reused': False, 'range_connections': 4}


def safe_zip_member(name: str, destination: Path):
    normalized = name.replace('\\', '/')
    windows = PureWindowsPath(name)
    relative = PurePosixPath(normalized)
    if not name or windows.drive or windows.is_absolute() or relative.is_absolute():
        raise ValueError('Absolute ZIP member is forbidden.')
    if any(component in {'..', ''} or ':' in component for component in relative.parts):
        raise ValueError('Unsafe ZIP member component.')
    target = destination.joinpath(*relative.parts).resolve()
    if not target.is_relative_to(destination.resolve()) or not target.is_relative_to(BASE.resolve()):
        raise ValueError('ZIP member escapes the isolated runtime directory.')
    return target


def extract_runtime(archive: Path, destination: Path):
    destination.mkdir(parents=True, exist_ok=True)
    members = []
    with zipfile.ZipFile(archive) as zipped:
        if sum(item.file_size for item in zipped.infolist()) > 1024 ** 3:
            raise ValueError('Unexpected runtime ZIP expansion size.')
        for item in zipped.infolist():
            target = safe_zip_member(item.filename, destination)
            if stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError('ZIP symlinks are forbidden.')
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if item.file_size > 512 * 1024 ** 2:
                raise ValueError('Unexpected large runtime ZIP member.')
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.extracting')
            with zipped.open(item) as source, temporary.open('wb') as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            digest = sha(temporary)
            if target.exists():
                if target.stat().st_size != item.file_size or sha(target) != digest:
                    raise ValueError('Existing runtime member differs from the verified official ZIP.')
                # A root-owned pilot may already have the identical EXE/DLL open.
                # Never replace a validated binary that is already installed.
                temporary.unlink()
            else:
                temporary.replace(target)
            members.append({'path': target.relative_to(BASE).as_posix(), 'bytes': item.file_size, 'sha256': digest})
    candidates = list(destination.rglob('llama-server.exe'))
    if len(candidates) != 1:
        raise ValueError('Expected exactly one official llama-server.exe.')
    return candidates[0], members


def probe(executable: Path, arguments: list[str]):
    result = subprocess.run([str(executable), *arguments], cwd=executable.parent, capture_output=True,
                            text=True, encoding='utf-8', errors='replace', timeout=30,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    combined = result.stdout + result.stderr
    if result.returncode != 0:
        raise RuntimeError('Official runtime argument probe failed: ' + combined[-1500:])
    return combined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-only', action='store_true')
    parser.add_argument('--small-model-only', action='store_true', help='Prepare only the separately tracked 0.8B memory fallback.')
    parser.add_argument('--include-small', action='store_true', help='After the 2B files, prepare the 0.8B fallback sequentially.')
    parser.add_argument('--large-model-only', action='store_true', help='Resume only 2B model files using the existing runtime, without extracting or executing it.')
    args = parser.parse_args()
    if args.small_model_only and args.include_small:
        parser.error('--small-model-only and --include-small are mutually exclusive')
    if args.large_model_only:
        if args.small_model_only or args.include_small or args.runtime_only:
            parser.error('--large-model-only cannot be combined with other setup modes')
        resume_large_model_only()
        return
    BASE.mkdir(parents=True, exist_ok=True)
    runtime_release = public_json(f'https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{RUNTIME_TAG}')
    matching = [asset for asset in runtime_release['assets'] if asset['name'] == RUNTIME_NAME]
    if len(matching) != 1 or matching[0]['size'] != RUNTIME_SIZE or matching[0].get('digest') != 'sha256:' + RUNTIME_SHA:
        raise ValueError('Official runtime release metadata does not match the frozen CPU artifact.')
    save(BASE / 'official_runtime_release.json', runtime_release)
    runtime_file = download(matching[0]['browser_download_url'], BASE / 'downloads' / RUNTIME_NAME, RUNTIME_SIZE, RUNTIME_SHA)
    executable, members = extract_runtime(Path(runtime_file['path']), BASE / 'runtime' / RUNTIME_TAG)
    version = probe(executable, ['--version'])
    help_text = probe(executable, ['--help'])
    (BASE / 'runtime_version.txt').write_text(version, encoding='utf-8')
    (BASE / 'runtime_server_help.txt').write_text(help_text, encoding='utf-8')
    models_folder = BASE / 'models' / 'Qwen3-VL-2B-Instruct-GGUF' / REVISION
    model_path = models_folder / MODEL_FILES[0][0]
    projector_path = models_folder / MODEL_FILES[1][0]
    required = ['--model', '--mmproj', '--threads', '--threads-batch', '--ctx-size', '--parallel', '--host', '--port', '--n-gpu-layers', '--no-mmproj-offload']
    missing = [flag for flag in required if flag not in help_text]
    if missing:
        raise RuntimeError('Runtime lacks comparison flags: ' + ', '.join(missing))
    argv = [str(executable), '--model', str(model_path), '--mmproj', str(projector_path),
            '--threads', '6', '--threads-batch', '6', '--ctx-size', '16384', '--parallel', '1',
            '--host', '127.0.0.1', '--port', '{PORT}', '--n-gpu-layers', '0', '--no-mmproj-offload']
    for flag, value in [('--batch-size', '512'), ('--ubatch-size', '256'), ('--image-max-tokens', '4096')]:
        if flag in help_text:
            argv.extend([flag, value])
    for optional in ['--offline', '--jinja', '--no-webui']:
        if optional in help_text:
            argv.append(optional)
    compatibility = probe(executable, [argument.replace('{PORT}', '9911') for argument in argv[1:]] + ['--help'])
    metadata = {'at_utc': utc(), 'repository': REPOSITORY, 'revision': REVISION,
                'runtime_tag': RUNTIME_TAG, 'runtime_release_url': runtime_release['html_url'],
                'runtime_zip': runtime_file, 'runtime_members': members, 'server_executable': str(executable),
                'server_executable_sha256': sha(executable), 'runtime_version': version.strip(),
                'required_flags_confirmed': required, 'argv_compatibility_help_probe_exit_code': 0,
                'recommended_argv_template': argv, 'model_path': str(model_path), 'projector_path': str(projector_path),
                'models_ready': False, 'inference_server_started': False, 'inference_api_calls': 0,
                'paid_jobs_or_api_calls': 0, 'pip_or_global_environment_modified': False,
                'cpu_threads': 6, 'context_size': 16384, 'initial_context_proposal': 8192,
                'pilot_context_reason': 'Reserve prompt+schema+OCR+vision+4096 output tokens; root will inspect actual process RAM.',
                'batch_size': 512, 'ubatch_size': 256, 'image_max_tokens': 4096,
                'parallel': 1, 'bind_host': '127.0.0.1'}
    if not args.small_model_only:
        save(BASE / 'runtime_setup.json', metadata)
    print(json.dumps({'event': 'runtime_ready', 'tag': RUNTIME_TAG, 'executable': str(executable), 'version': version.strip()}), flush=True)
    if args.runtime_only:
        return
    if args.small_model_only:
        prepare_small_model(metadata)
        return
    files = []
    for name, size, digest in MODEL_FILES:
        url = f'https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}'
        files.append(ranged_download(url, models_folder / name, size, digest))
    metadata.update(at_utc=utc(), models_ready=True, model_files=files)
    save(BASE / 'runtime_setup.json', metadata)
    save(BASE / 'setup_status.json', {'at_utc': utc(), 'event': 'setup_complete', 'runtime_tag': RUNTIME_TAG, 'models_ready': True})
    print(json.dumps({'event': 'setup_complete', 'model_files': files, 'server_executable': str(executable), 'metadata': str(BASE / 'runtime_setup.json')}), flush=True)
    if args.include_small:
        prepare_small_model(metadata)


def small_model_metadata(runtime_metadata):
    folder = BASE / 'models' / 'Qwen3.5-0.8B-GGUF' / SMALL_REVISION
    model_path, projector_path = (folder / row[0] for row in SMALL_FILES)
    metadata = {**runtime_metadata, 'at_utc': utc(), 'repository': SMALL_REPOSITORY,
                'revision': SMALL_REVISION, 'models_ready': False,
                'model_path': str(model_path), 'projector_path': str(projector_path),
                'memory_fallback': True, 'do_not_run_with_2b_simultaneously': True}
    metadata.pop('model_files', None)
    argv = list(metadata['recommended_argv_template'])
    argv[argv.index('--model') + 1] = str(model_path)
    argv[argv.index('--mmproj') + 1] = str(projector_path)
    argv.extend(['--chat-template-kwargs', json.dumps({'enable_thinking': False}, separators=(',', ':'))])
    metadata['recommended_argv_template'] = argv
    metadata['downloads_started'] = False
    metadata['thinking_enabled'] = False
    return metadata


def prepare_small_model(runtime_metadata):
    metadata = small_model_metadata(runtime_metadata)
    folder = Path(metadata['model_path']).parent
    metadata['downloads_started'] = True
    probe(Path(metadata['server_executable']), [argument.replace('{PORT}', '9911') for argument in metadata['recommended_argv_template'][1:]] + ['--help'])
    metadata['small_argv_compatibility_help_probe_exit_code'] = 0
    save(BASE / 'small_model_setup.json', metadata)
    files = []
    for name, size, digest in SMALL_FILES:
        url = f'https://huggingface.co/{SMALL_REPOSITORY}/resolve/{SMALL_REVISION}/{name}'
        files.append(ranged_download(url, folder / name, size, digest, status_file=BASE / 'small_setup_status.json'))
    metadata.update(at_utc=utc(), models_ready=True, model_files=files)
    save(BASE / 'small_model_setup.json', metadata)
    save(BASE / 'small_setup_status.json', {'at_utc': utc(), 'event': 'setup_complete', 'models_ready': True})
    print(json.dumps({'event': 'small_model_setup_complete', 'model_files': files,
                      'metadata': str(BASE / 'small_model_setup.json')}), flush=True)


def resume_large_model_only():
    """Keep a root-owned 0.8B pilot untouched while only model bytes transfer."""
    metadata_path = BASE / 'runtime_setup.json'
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    if metadata['repository'] != REPOSITORY or metadata['revision'] != REVISION:
        raise ValueError('Existing 2B metadata does not match the frozen artifact.')
    runtime_before = {}
    for member in metadata['runtime_members']:
        path = BASE / member['path']
        if not path.resolve().is_relative_to((BASE / 'runtime').resolve()):
            raise ValueError('Runtime manifest path escapes the isolated runtime.')
        runtime_before[member['path']] = sha(path)
        if runtime_before[member['path']] != member['sha256']:
            raise ValueError('Existing runtime differs from the verified official ZIP.')
    folder = Path(metadata['model_path']).parent
    files = []
    for name, size, digest in MODEL_FILES:
        url = f'https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}'
        files.append(ranged_download(url, folder / name, size, digest))
    runtime_after = {name: sha(BASE / name) for name in runtime_before}
    if runtime_before != runtime_after:
        raise ValueError('The existing runtime changed during model-only downloads.')
    argv = list(metadata['recommended_argv_template'])
    argv[argv.index('--ctx-size') + 1] = '8192'
    for flag, value in [('--cache-type-k', 'q8_0'), ('--cache-type-v', 'f16')]:
        if flag in argv:
            argv[argv.index(flag) + 1] = value
        else:
            argv.extend([flag, value])
    metadata.update(at_utc=utc(), models_ready=True, download_paused=False, model_files=files,
                    recommended_argv_template=argv, context_size=8192, cache_type_k='q8_0', cache_type_v='f16',
                    pilot_memory_target_estimate_gib=2.5, runtime_reused_without_execution=True,
                    runtime_files_unchanged=True, runtime_files_verified_count=len(runtime_before))
    save(metadata_path, metadata)
    save(BASE / 'setup_status.json', {'at_utc': utc(), 'event': 'setup_complete', 'models_ready': True,
                                    'runtime_files_unchanged': True, 'runtime_reused_without_execution': True})
    print(json.dumps({'event': 'large_model_setup_complete', 'model_files': files,
                      'metadata': str(metadata_path), 'runtime_files_unchanged': True}), flush=True)


if __name__ == '__main__':
    main()
