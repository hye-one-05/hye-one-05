"""Bounded engineering check of synthetic damage, not camera evaluation."""
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image, ImageEnhance, ImageFilter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from check_label_inputs import extract


def main():
    from eyes.budget import summary
    from eyes.personalization import Profile,describe
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=ROOT/'experiments/image_stress'/stamp;out.mkdir(parents=True)
    inputs=ROOT/'.local/stress_inputs'/stamp;inputs.mkdir(parents=True)
    row=next(x for x in json.loads((ROOT/'data/manifests/label_catalog.json').read_text(encoding='utf-8')) if x['id']=='L002')
    assert row['split']=='development'
    source=ROOT/row['image_path'];image=Image.open(source).convert('RGB')
    small=image.copy();small.thumbnail((240,240));small=small.filter(ImageFilter.GaussianBlur(1.8))
    variants=[('dim',ImageEnhance.Brightness(image).enhance(.35)),
              ('small_blurred',small),('rotated_90',image.transpose(Image.Transpose.ROTATE_90))]
    jobs=[]
    for name,variant in variants:
        path=inputs/(name+'.jpg');variant.save(path,'JPEG',quality=65)
        jobs.append(path)
    config={'scope':'synthetic corruption of development manufacturer label L002; not camera or independent human gold',
            'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'variants':[{ 'name':name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'size':list(v.size)} for (name,v),p in zip(variants,jobs)],
            'budget_before':summary()}
    frozen=[*sorted((ROOT/'src/eyes').glob('*.py')),ROOT/'prompts/extract_product_v2.txt',Path(__file__),ROOT/'scripts/check_label_inputs.py']
    config['source_files']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in frozen}
    for p in frozen:
        target=out/'source_snapshot'/p.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
    results=[]
    with ProcessPoolExecutor(max_workers=2) as pool:
        for (name,_),fact in zip(variants,pool.map(extract,[str(p) for p in jobs])):
            if 'error' in fact:result={'name':name,**fact}
            else:
                outputs={a:describe([fact['verified']],Profile(allergens=[a],sugar_limit_g_per_100g=10)) for a in ['우유','땅콩','밀']}
                result={'name':name,'decisions':{a:outputs[a]['allergen_results'][0]['decision'] for a in outputs},
                        'sugar':fact['verified']['sugar'],'cache_hit':fact['cache_hit'],'latency_seconds':fact['latency_seconds'],
                        'outputs':outputs}
                (out/(name+'_extraction.json')).write_text(json.dumps(fact,ensure_ascii=False,indent=2),encoding='utf-8')
            results.append(result)
            (out/'checks.json').write_text(json.dumps({'config':config,'results':results,'budget_after':summary()},ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({k:v for k,v in result.items() if k!='outputs'},ensure_ascii=False),flush=True)
    print('LOG',out,flush=True)


if __name__=='__main__':main()
