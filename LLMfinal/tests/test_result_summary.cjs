const assert=require('node:assert/strict');
const {sections,compactSummary,detailsText}=require('../web/result_details.js');
const checks=[];function test(name,fn){fn();checks.push(name);}
const base={source_mode:'label',allergen_results:[],avoid_results:[],needs_additional_image:false};
test('mass-normalized sugar preference reaches the compact and full result',()=>{
 const d={...base,sugar:{basis:'1봉지(50g)당',value_g:2.4},sugar_comparison:{decision:'EXCEEDS_LIMIT',value_g_per_100g:4.8,limit_g_per_100g:4}};
 assert.match(compactSummary(d).groups[0].items[0],/100g당 4\.8g.*초과/);
 assert.match(sections(d).warnings[0].text,/100g당 4\.8g.*초과/);
 assert.match(sections(d).description,/50g.*2\.4g/);
 const unknown={...d,sugar_comparison:{decision:'UNKNOWN'}};
 assert.match(compactSummary(unknown).groups[0].items[0],/확인 필요/);
 assert.doesNotMatch(compactSummary(unknown).groups[0].items[0],/이하|초과/);
});
test('contains precaution and insufficient information remain simultaneously visible',()=>{
 const summary=compactSummary({...base,allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'땅콩',decision:'MAY_CONTAIN'},{allergen:'밀',decision:'UNKNOWN'}]});
 assert.deepEqual(summary.groups.map(x=>x.kind),['CONTAINS','MAY_CONTAIN','UNKNOWN']);
 for(const word of ['우유','땅콩','밀'])assert(summary.groups.some(x=>x.items.includes(word)));
 assert.equal(summary.totalConditions,3);
});
test('read-panel nonappearance and lack of information never collapse into absence',()=>{
 const s=compactSummary({...base,allergen_results:[{allergen:'우유',decision:'NOT_DECLARED_IN_READ_LABEL'},{allergen:'땅콩',decision:'UNKNOWN'}]});
 assert.equal(s.groups.length,2);assert.match(s.groups.find(x=>x.kind==='NOT_DECLARED_IN_READ_LABEL').note,/없다는 뜻은 아니/);
 assert.equal(s.groups.find(x=>x.kind==='UNKNOWN').label,'정보 부족');
});
test('source conflict has its own held judgement and is not presented as a positive fact',()=>{
 const s=compactSummary({...base,allergen_results:[{allergen:'우유',decision:'CONTAINS',source_conflict:true}]});
 assert.deepEqual(s.groups.map(x=>x.kind),['CONFLICT']);assert.equal(s.groups[0].note,'판단 보류');
 const full=detailsText({...base,allergen_results:[{allergen:'우유',decision:'CONTAINS',source_conflict:true}]});assert.match(full,/표시가 달라 판단 보류/);assert.doesNotMatch(full,/함유 표시 확인/);
});
test('compound ingredient name and ratio survive in the full caution text',()=>{
 const data={...base,allergen_results:[{allergen:'우유',decision:'CONTAINS',source_kind:'composition_statement',ingredient_text:'복합크림의 전지분유',percent:12.5}]};
 assert.match(compactSummary(data).groups[0].items[0],/관련 원료 구성비 12\.5%/);
 assert.match(detailsText(data),/복합크림의 전지분유 12\.5%/);
});
test('literal ingredient evidence is distinct from a formal notice',()=>{
 const data={...base,allergen_results:[{allergen:'밀',decision:'CONTAINS',source_kind:'ingredient_table',ingredient_text:'복합시즈닝의 밀가루'}]};
 assert.match(compactSummary(data).groups[0].items[0],/관련 원료/);
 assert.match(sections(data).warnings[0].text,/복합시즈닝의 밀가루/);
});
test('variant-common scope is retained in compact language',()=>{
 const s=compactSummary({...base,allergen_results:[{allergen:'우유',decision:'MAY_CONTAIN',source_kind:'variant_common'}]});
 assert.match(s.groups[0].items[0],/사진의 모든 맛 공통/);
});
test('found and unknown avoided ingredients are both visible without truncation',()=>{
 const data={...base,avoid_results:[{ingredient:'카페인',decision:'FOUND'},{ingredient:'매우 긴 이름의 개인 기피 성분',decision:'UNKNOWN'}]};
 const s=compactSummary(data);assert.deepEqual(s.groups.map(x=>x.kind),['FOUND','AVOID_UNKNOWN']);
 assert(s.groups[1].items.includes('매우 긴 이름의 개인 기피 성분'));
 assert.match(detailsText(data),/매우 긴 이름의 개인 기피 성분/);
});
test('duplicate decisions do not inflate condition counts',()=>{
 const s=compactSummary({...base,allergen_results:[{allergen:'우유',decision:'CONTAINS'},{allergen:'우유',decision:'CONTAINS'}]});
 assert.equal(s.groups[0].count,1);assert.deepEqual(s.groups[0].items,['우유']);
});
test('all ten allergy and five avoided names remain in the data for display',()=>{
 const names=['우유','땅콩','밀','대두','달걀','새우','오징어','게','조개류','메밀'];const avoid=Array.from({length:5},(_,i)=>'긴 기피 성분 '+i);
 const d={...base,allergen_results:names.map((allergen,i)=>({allergen,decision:['CONTAINS','MAY_CONTAIN','UNKNOWN','NOT_DECLARED_IN_READ_LABEL'][i%4]})),avoid_results:avoid.map((ingredient,i)=>({ingredient,decision:i%2?'FOUND':'UNKNOWN'}))};
 const text=compactSummary(d).groups.flatMap(x=>x.items).join(' ');
 for(const name of [...names,...avoid])assert(text.includes(name),name);
 assert.equal(compactSummary(d).totalConditions,15);
});
test('next capture points to nutrition, ingredient, or identity region without altering facts',()=>{
 for(const [region,target] of [['영양성분표의 당류와 기준량','영양성분표'],['원재료·알레르기 표시와 상품명','원재료·알레르기'],['제품명·맛·용량','앞면']]){
  const d={...base,needs_additional_image:true,requested_region:region};const copy=JSON.stringify(d);assert(compactSummary(d).nextStep.includes(target));assert.equal(JSON.stringify(d),copy);
 }
});
test('empty or missing food facts do not turn into a no-allergen guarantee',()=>{
 const s=compactSummary(base);assert.deepEqual(s.groups,[]);assert.equal(s.nextStep,'');assert.doesNotMatch(detailsText(base),/안전합니다|알레르기가 없|먹어도/);
});
test('normalization leaves original response object intact',()=>{
 const d={...base,allergen_results:[{allergen:' 우유 ',decision:'UNKNOWN'}],sugar:{basis:'100g당',value_g:2.4}};const copy=JSON.stringify(d);
 compactSummary(d);sections(d);detailsText(d);assert.equal(JSON.stringify(d),copy);
});
test('provider fallback status is displayed literally without changing the decision',()=>{
 const notice='AI 연결이 원활하지 않아 이번 사진에서 읽힌 표시로 먼저 확인했어요.';
 const d={...base,processing_notice:notice,allergen_results:[{allergen:'우유',decision:'UNKNOWN'}]};
 const s=compactSummary(d);assert.equal(s.processingNotice,notice);assert.equal(s.groups[0].kind,'UNKNOWN');
 assert.equal(compactSummary(base).processingNotice,'');
});
console.log(JSON.stringify({passed:true,checks:checks.length,new_model_api_calls:0,scope:'Pure presentation grouping over existing decisions; no model, DB, or new food inference.'}));
