"""Make a source-only local handoff ZIP. Never upload or include local secrets."""
from pathlib import Path
import json
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.credentials import load_gemini_api_key,load_haccp_api_key,CredentialError

roots=['src','web','prompts','tests','scripts','docs','data/manifests','data/annotations','data/products','assets/branding']
files={p for part in roots for p in (ROOT/part).rglob('*') if p.is_file() and '__pycache__' not in p.parts}
files.update(ROOT/name for name in ['app.py','README.md','AGENTS.md','.gitignore','requirements.txt','requirements-lock.txt','start.ps1','start.cmd','start-laptop.cmd','start-demo.cmd','start-android.cmd','setup.ps1','set-haccp-key.cmd'])
latest=json.loads((ROOT/'experiments/evaluation/latest.json').read_text(encoding='utf-8'))
files.add(ROOT/'experiments/evaluation/latest.json')
files.update(p for p in (ROOT/latest['directory']).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
development_runs=sorted((ROOT/'experiments/development_links').glob('*/checks.json'))
if development_runs:files.update(development_runs[-1].parent.glob('*.json'))
for directory in ['label_checks','image_stress','local_readiness','accessibility','profile_voice','development_ocr','comparison_v3','screen_regression_v3','ingredient_v5','reliability_v6','dashboard_ui','free_mode','accounts_camera','product_db','single_screen','haccp_expansion','front_lookup','front_auto_v2','label_guidance','service_verification','assisted_review','assistant_visual_review','allergen_recovery_v1','speech_readiness','camera_devices','analysis_recovery','demo_readiness','laptop_service','performance_20261128','front_speed_v3','front_identity_v4','front_refine_v5']:
    files.update(p for p in (ROOT/'experiments'/directory).rglob('*')
                 if p.is_file() and p.suffix in {'.json','.jsonl','.py','.txt','.csv','.js','.cjs','.html','.css','.md'} and '__pycache__' not in p.parts)
files={p for p in files if p.name!='package_verification.json'}
secrets=[]
for loader in [load_gemini_api_key,load_haccp_api_key]:
    try:secrets.append(loader().encode('utf-8'))
    except CredentialError:pass
violations=[str(p.relative_to(ROOT)) for p in files if any(secret and secret in p.read_bytes() for secret in secrets)]
if violations:raise RuntimeError('Plaintext key found in package candidates: '+', '.join(violations))
target=ROOT/'EYES_로컬소스.zip'
target.parent.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
 for p in sorted(files):archive.write(p,'EYES/'+p.relative_to(ROOT).as_posix())
with zipfile.ZipFile(target) as archive:
 names=archive.namelist()
 assert not any('/.local/' in n or '/.venv/' in n or '/data/raw/' in n or '/references/originals/' in n for n in names)
 assert archive.testzip() is None
print(json.dumps({'zip':str(target),'files':len(files),'bytes':target.stat().st_size,'plaintext_key_matches':0,'excluded':'credentials, caches, venv, manufacturer originals, personal source attachments'},ensure_ascii=False))
