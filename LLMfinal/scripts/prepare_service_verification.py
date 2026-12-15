"""Freeze ten existing public images; never synthesize human ground truth."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from eyes.imaging import prepare_image

def main():
    target=ROOT/'data/manifests/service_verification_v1.json'
    if target.exists():
        print('Protocol already frozen; not overwritten.');return
    source=[]
    for name in ['catalog.json','label_catalog.json']:
        source+=json.loads((ROOT/'data/manifests'/name).read_text(encoding='utf-8'))
    selected=[f'S{i:03}' for i in range(1,9)]+['L002','L003'];rows=[]
    for sid in selected:
        row=next(x for x in source if x['id']==sid);data=(ROOT/row['image_path']).read_bytes();_,meta=prepare_image(data)
        rows.append({'id':sid,'name':row['name'],'image_path':row['image_path'],'image_sha256':hashlib.sha256(data).hexdigest(),
                     'normalized_sha256':meta['sha256'],'source_url':row['source_url'],'source_type':row['source_type'],
                     'original_split':row['split'],'scope':'previously used public development material; not a new heldout or physical-camera sample'})
    protocol={'version':'service_verification_v1','profile':{'allergens':['우유','땅콩','밀'],'avoid_ingredients':[],
        'sugar_limit_g_per_100g':10,'explanation_length':'standard'},'methods':['VLM_ONLY','EVIDENCE_NO_DB','EYES_DB'],
        'primary_reference':'human review frozen before scoring; do not prefill model/DB food facts',
        'primary_metrics_pending':True,'comparison_scope':'single same full input image and same virtual profile; EYES_DB additionally accesses frozen product DB, not an OCR-only ablation',
        'latency_scope':'record cache/fresh provenance separately; mixed cache times are not a speed benchmark',
        'samples':rows}
    target.write_text(json.dumps(protocol,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'protocol':target.relative_to(ROOT).as_posix(),'products':len(rows),'human_reviews_created':0}))

if __name__=='__main__':main()
