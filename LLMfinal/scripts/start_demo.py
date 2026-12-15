"""Start/reuse a matching local cache-only server without stopping other apps."""
import argparse,json,os,socket,subprocess,sys,time,webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from eyes.demo_runtime import preflight,probe_server
from eyes.runtime import build_fingerprint,cache_runtime_root


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true');parser.add_argument('--check',action='store_true');parser.add_argument('--port',type=int,default=8770);args=parser.parse_args()
    if not 1024<=args.port<=65525:raise SystemExit('Choose a local port from 1024 to 65525.')
    readiness=preflight(require_ocr=False);out=ROOT/'experiments/demo_readiness';out.mkdir(parents=True,exist_ok=True)
    (out/'preflight.json').write_text(json.dumps(readiness,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.check:print(json.dumps(readiness,ensure_ascii=False));return 0 if readiness['ready'] else 1
    if not readiness['ready']:
        print(json.dumps(readiness,ensure_ascii=False));print('Offline demo assets are missing. Prepare dependencies/models and the public examples first. Nothing was downloaded.');return 1
    cache_runtime_root();build=build_fingerprint();ports=list(range(args.port,args.port+10))
    for port in ports:
        if probe_server(port,build):
            record={'url':f'http://127.0.0.1:{port}','reused':True,'build_id':build,'offline_demo':True};break
    else:
        for port in ports:
            with socket.socket() as listener:
                try:listener.bind(('127.0.0.1',port))
                except OSError:continue
            env={**os.environ,'EYES_OFFLINE_DEMO':'1','PYTHONIOENCODING':'utf-8','HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK':'True'}
            # Do not pass keys through this launcher, even if inherited by the shell.
            env.pop('GEMINI_API_KEY',None);env.pop('HACCP_API_KEY',None)
            logs=ROOT/'.local/demo_server';logs.mkdir(parents=True,exist_ok=True)
            with (logs/f'{port}.out.txt').open('ab') as stdout,(logs/f'{port}.err.txt').open('ab') as stderr:
                process=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            deadline=time.monotonic()+35
            while time.monotonic()<deadline:
                if probe_server(port,build):break
                if process.poll() is not None:break
                time.sleep(.2)
            if probe_server(port,build):
                record={'url':f'http://127.0.0.1:{port}','reused':False,'build_id':build,'offline_demo':True};break
            if process.poll() is None:
                print('The demo server has not become ready. Check .local/demo_server. Existing servers were not stopped.');return 1
        else:print('No local demo port is available. Existing servers were not stopped.');return 1
    (out/'launch.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(record,ensure_ascii=False))
    if not args.no_browser:webbrowser.open(record['url'])
    return 0


if __name__=='__main__':raise SystemExit(main())
