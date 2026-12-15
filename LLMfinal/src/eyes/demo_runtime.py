"""Read-only launch checks for the prepared laptop, without model downloads."""
from pathlib import Path
import importlib.util
import json
import urllib.request
from .config import ROOT,LOCAL
from .runtime import missing_ocr_assets


def preflight(root=ROOT,local=LOCAL,*,require_examples=True,require_ocr=True):
    core=['uvicorn','fastapi','PIL','pydantic','httpx','python_multipart']
    ocr=['numpy','cv2','paddleocr','paddle']
    missing_core=[name for name in core if importlib.util.find_spec(name) is None]
    missing_ocr=[name for name in ocr if importlib.util.find_spec(name) is None]
    missing_modules=missing_core+(missing_ocr if require_ocr else [])
    missing_models=missing_ocr_assets(local)
    rows=[]
    for name in ['catalog.json','label_catalog.json','product_db_demos.json','front_auto_demos.json']:
        path=root/'data/manifests'/name
        if path.is_file():rows.extend(json.loads(path.read_text(encoding='utf-8')))
    available=[row['id'] for row in rows if row.get('split')=='development' and all((root/row[k]).is_file() for k in ['image_path','partial_image_path'])]
    public_ids=['replay-l002','replay-s001','replay-nacho-db']
    public_available=[sid for sid in public_ids if (root/'data/public_demo'/f'{sid}.json').is_file()]
    available+=public_available
    needed=(public_ids if not require_ocr else ['C001','F001','S001']) if require_examples else []
    return {'ready':not missing_modules and (not require_ocr or not missing_models) and all(x in available for x in needed),
            'missing_modules':missing_modules,'missing_models':missing_models,'available_examples':available,
            'required_examples':needed,'missing_examples':[x for x in needed if x not in available],
            'core_ready':not missing_core,'ocr_ready':not missing_ocr and not missing_models,
            'ocr_required_for_startup':require_ocr,
            'downloads_performed':False,'physical_camera_verified':False,'real_audio_verified':False}


def probe_server(port,build_id):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1) as response:data=json.load(response)
        return data.get('status')=='ok' and data.get('offline_demo') is True and data.get('build_id')==build_id
    except (OSError,ValueError):return False
