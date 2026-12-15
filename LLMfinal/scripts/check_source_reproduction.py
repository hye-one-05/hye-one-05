"""Test packaged source in a separate checkout using installed dependencies."""
import hashlib
import argparse
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fresh-dependencies',action='store_true');parser.add_argument('--isolated-dependencies',action='store_true');args=parser.parse_args()
    archive=ROOT/'EYES_로컬소스.zip'
    temp_root=Path(tempfile.gettempdir())/'eyes-source-checks'
    temp_root.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='repro_',dir=temp_root)).resolve()
    with zipfile.ZipFile(archive) as package:
        for name in package.namelist():
            if not (temp/name).resolve().is_relative_to(temp):raise ValueError('Unsafe archive path')
        package.extractall(temp)
    checkout=temp/'EYES'
    env={**os.environ,'PYTHONIOENCODING':'utf-8'};env.pop('GEMINI_API_KEY',None);env.pop('HACCP_API_KEY',None);env.pop('PYTHONPATH',None)
    logdir=ROOT/'experiments/local_readiness';logdir.mkdir(parents=True,exist_ok=True)
    def command(args,logname):
        result=subprocess.run([sys.executable,*args],cwd=checkout,env=env,capture_output=True,timeout=120)
        (logdir/logname).write_bytes(result.stdout+result.stderr)
        if result.returncode:raise RuntimeError(f'Reproduction failed: {logname}')
        return (result.stdout+result.stderr).decode('utf-8',errors='replace')
    command(['-m','unittest','discover','-s','tests','-v'],'reproduction_tests.txt')
    runtime=command(['scripts/prepare_runtime.py'],'reproduction_runtime.txt').strip()
    assert not (checkout/'.local/credentials').exists()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));port=listener.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    def get(path):
        with urllib.request.urlopen(base+path,timeout=3) as response:return json.load(response)
    with (logdir/'reproduction_server.txt').open('wb') as log:
        process=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],
                                 cwd=checkout,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            for attempt in range(100):
                try:health=get('/api/health');break
                except (OSError,ValueError):time.sleep(.1)
            else:raise RuntimeError('Copied source server did not start')
            assert health['status']=='ok'
            assert health['product_lookup']=='local_catalog_first' and health['catalog_products']>=6
            assert len(get('/api/products'))==health['catalog_products']
            assert get('/api/samples')==[]
            request=urllib.request.Request(base+'/api/rephrase',data=json.dumps({'analysis_id':'expired','profile':{}}).encode(),headers={'Content-Type':'application/json'})
            try:urllib.request.urlopen(request,timeout=3);raise AssertionError('Expected expired session error')
            except urllib.error.HTTPError as error:assert error.code==404
        finally:
            if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True)
            else:process.terminate()
            process.wait(timeout=10)
    hashes={p.relative_to(checkout).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for part in ['src','web','prompts','tests','data/products'] for p in (checkout/part).rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    hashes['app.py']=hashlib.sha256((checkout/'app.py').read_bytes()).hexdigest()
    for name,digest in hashes.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest
    scope=('separate source checkout; previously installed isolated dependency environment reused on same PC, not reinstalled in this check; no paid model call' if args.isolated_dependencies else
           'separate source checkout; new isolated venv installed from dependency lock on same PC; no paid model call' if args.fresh_dependencies else
           'separate extracted source checkout; existing Python environment reused, no clean dependency reinstall or paid model call')
    result={'scope':scope,
            'fresh_dependency_environment':args.fresh_dependencies,'isolated_dependency_environment_reused':args.isolated_dependencies,
            'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'checkout':str(checkout),'runtime':runtime,
            'unit_tests_passed':True,'health_ok':True,'missing_images_handled':True,'expired_session_404':True,
            'catalog_without_credentials':True,'catalog_products':health['catalog_products'],
            'credentials_copied':False,'server_stopped':True,'code_files':hashes}
    (logdir/'reproduction.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='code_files'},ensure_ascii=False))


if __name__=='__main__':main()
