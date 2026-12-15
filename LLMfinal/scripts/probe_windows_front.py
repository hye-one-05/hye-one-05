"""Native Windows OCR on public development images, no external inference."""
import base64,io,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from PIL import Image
from eyes.imaging import prepare_image
from eyes.ocr import read_front_image
from eyes.privacy import retention_scope

def main():
    p=subprocess.Popen(['C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(ROOT/'scripts/windows_ocr_worker.ps1')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',creationflags=subprocess.CREATE_NO_WINDOW)
    out=[]
    try:
        for i,c in enumerate(json.loads((ROOT/'experiments/front_auto_v2/dataset.json').read_text(encoding='utf-8'))[:12]):
            normal,_=prepare_image((ROOT/c['path']).read_bytes());image=Image.open(io.BytesIO(normal)).convert('RGB')
            with retention_scope(False):geometry=read_front_image(normal)
            for kind,box in [('object',geometry['crop_box']),('full',[0,0,image.width,image.height])]:
                crop=image.crop(box);scale=min(6,2400/max(crop.size));crop=crop.resize((round(crop.width*scale),round(crop.height*scale)),Image.Resampling.LANCZOS)
                stream=io.BytesIO();crop.save(stream,'PNG');request={'id':str(i)+kind,'image':base64.b64encode(stream.getvalue()).decode()}
                start=time.perf_counter();p.stdin.write(json.dumps(request)+'\n');p.stdin.flush();line=p.stdout.readline()
                if not line:raise RuntimeError('Native OCR worker exited')
                result=json.loads(line);out.append({'case':c,'view':kind,'box':box,'scale':scale,'seconds':time.perf_counter()-start,'native':result})
                print(json.dumps({'name':c['name'],'view':kind,'words':[w['text'] for w in result.get('words',[])],'seconds':round(time.perf_counter()-start,3)},ensure_ascii=False),flush=True)
        target=ROOT/'experiments/front_identity_v4/diagnosis/native.json';target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    finally:
        p.stdin.close()
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:p.kill();p.wait()

if __name__=='__main__':main()
