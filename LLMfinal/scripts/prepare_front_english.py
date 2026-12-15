"""Install one free official English OCR model locally, with bounded extraction."""
from pathlib import Path
import hashlib,io,json,sys,tarfile,urllib.request
ROOT=Path(__file__).resolve().parents[1]
URL='https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/en_PP-OCRv5_mobile_rec_infer.tar'
FILES={'inference.json','inference.pdiparams','inference.yml'}
ARCHIVE_SHA256='e595b4cf2ffad19fbb5a61ba345d63939577a3ab8717b6e5995642590c9101b4'

def main():
    target=ROOT/'.local/models/paddlex/official_models/en_PP-OCRv5_mobile_rec'
    assert target.resolve().is_relative_to((ROOT/'.local').resolve())
    if all((target/n).is_file() for n in FILES):print('English OCR model already installed.');return
    with urllib.request.urlopen(URL,timeout=30) as response:data=response.read(20_000_001)
    if len(data)>20_000_000:raise ValueError('Model download exceeds 20 MB')
    if hashlib.sha256(data).hexdigest()!=ARCHIVE_SHA256:raise ValueError('Official model archive changed; review it before installation')
    target.mkdir(parents=True,exist_ok=True);saved=[];total=0
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            name=Path(member.name).name
            if not member.isfile() or name not in FILES:continue
            if member.size>20_000_000:raise ValueError('Model member too large')
            total+=member.size
            if total>30_000_000:raise ValueError('Expanded model exceeds 30 MB')
            stream=archive.extractfile(member)
            if stream is None:raise ValueError('Model member missing')
            (target/name).write_bytes(stream.read());saved.append(name)
    if set(saved)!=FILES:raise ValueError('Required model files missing')
    metadata={'model':'en_PP-OCRv5_mobile_rec','source':URL,'archive_sha256':hashlib.sha256(data).hexdigest(),'download_bytes':len(data),'expanded_bytes':total,'cost_krw':0,'training_performed':False}
    (ROOT/'.local/front_english_install.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(metadata,ensure_ascii=False))

if __name__=='__main__':main()
