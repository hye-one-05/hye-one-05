"""Keep each checkout's OCR models in its own project-local cache."""
import hashlib
import os
from pathlib import Path
import subprocess
import functools
from .config import LOCAL


def missing_ocr_assets(local=LOCAL):
    base=local/'models/paddlex/official_models'
    return [f'{name}/{file}' for name in ['PP-OCRv5_mobile_det','korean_PP-OCRv5_mobile_rec']
            for file in ['inference.json','inference.pdiparams'] if not (base/name/file).is_file() or (base/name/file).stat().st_size==0]


@functools.lru_cache(maxsize=1)
def build_fingerprint():
    from .config import ROOT
    paths=[ROOT/'app.py']
    for directory in ['src/eyes','web','prompts','data/products']:
        paths.extend(p for p in (ROOT/directory).rglob('*') if p.is_file() and p.suffix in {'.py','.js','.css','.html','.json','.txt'})
    digest=hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode());digest.update(b'\0');digest.update(path.read_bytes())
    return digest.hexdigest()[:24]




def cache_runtime_root(create: bool = True) -> Path:
    target=LOCAL.resolve()
    if create:target.mkdir(parents=True,exist_ok=True)
    if os.name!='nt' or str(target).isascii():return target
    digest=hashlib.sha256(str(target).lower().encode('utf-8')).hexdigest()[:12]
    alias=Path(os.environ['LOCALAPPDATA'])/f'EYES-runtime-{digest}'
    if not alias.exists() and create:
        env={**os.environ,'EYES_CACHE_ALIAS':str(alias),'EYES_CACHE_TARGET':str(target)}
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                        "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:EYES_CACHE_ALIAS -Target $env:EYES_CACHE_TARGET | Out-Null"],
                       env=env,check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    if not alias.exists() or alias.resolve()!=target:
        raise RuntimeError('OCR 캐시 경로를 확인하지 못했습니다. start.ps1로 실행해 주세요.')
    return alias
