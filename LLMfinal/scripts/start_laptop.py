"""Start the current laptop service; preserve the user's Free-only API policy."""
import argparse,json,os,socket,subprocess,sys,time,urllib.request,webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.demo_runtime import preflight
from eyes.runtime import build_fingerprint,cache_runtime_root


def probe(port,build):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1) as response:health=json.load(response)
        return health if health.get('status')=='ok' and health.get('build_id')==build and health.get('offline_demo') is False else None
    except (OSError,ValueError):return None


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true');parser.add_argument('--check',action='store_true');parser.add_argument('--port',type=int,default=8780);args=parser.parse_args()
    if not 1024<=args.port<=65525:raise SystemExit('Choose a local port from 1024 to 65525.')
    ready=preflight(require_examples=False);out=ROOT/'experiments/laptop_service';out.mkdir(parents=True,exist_ok=True)
    (out/'preflight.json').write_text(json.dumps(ready,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.check:print(json.dumps(ready,ensure_ascii=False));return 0 if ready['ready'] else 1
    if not ready['ready']:
        print(json.dumps(ready,ensure_ascii=False));print('Run setup.ps1 to prepare the missing dependencies. Nothing was downloaded.');return 1
    cache_runtime_root();build=build_fingerprint();ports=range(args.port,args.port+10)
    for port in ports:
        if probe(port,build):record={'url':f'http://127.0.0.1:{port}','reused':True,'build_id':build};break
    else:
        for port in ports:
            with socket.socket() as sock:
                try:sock.bind(('127.0.0.1',port))
                except OSError:continue
            env={**os.environ,'PYTHONIOENCODING':'utf-8','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK':'True'}
            # A separate normal process uses the saved policy; no policy file is edited.
            for name in ['EYES_OFFLINE_DEMO','GEMINI_API_KEY','HACCP_API_KEY']:env.pop(name,None)
            logs=ROOT/'.local/laptop_server';logs.mkdir(parents=True,exist_ok=True)
            with (logs/f'{port}.out.txt').open('ab') as stdout,(logs/f'{port}.err.txt').open('ab') as stderr:
                process=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            deadline=time.monotonic()+35
            while time.monotonic()<deadline:
                if probe(port,build):break
                if process.poll() is not None:break
                time.sleep(.2)
            if probe(port,build):record={'url':f'http://127.0.0.1:{port}','reused':False,'build_id':build};break
            print('The service did not become ready. Check .local/laptop_server. Other servers were not stopped.');return 1
        else:print('No free laptop port was found. Other servers were not stopped.');return 1
    health=probe(port,build)
    record.update(offline_demo=False,external_ai_enabled=health['external_ai_enabled'],api_mode=health['api_mode'])
    (out/'launch.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))
    if not args.no_browser:webbrowser.open(record['url'])
    return 0


if __name__=='__main__':raise SystemExit(main())
