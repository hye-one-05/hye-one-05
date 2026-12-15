const assert=require('node:assert/strict');
const {normalizeText}=require('../web/speech_output.js');
assert.equal(normalizeText('상품 DB 기준 92g, 250mL, 우유 2.4%입니다.'),'상품 정보 기준 92 그램, 250 밀리리터, 우유 2.4 퍼센트입니다.');
assert.equal(normalizeText('당류는 100g당 2.4 g입니다.'),'당류는 100 그램당 2.4 그램입니다.');
assert.equal(normalizeText('0g과 0.5mg, 1kg'),'0 그램과 0.5 밀리그램, 1 킬로그램');
assert.equal(normalizeText('DB와 현재 사진의 표시가 달라요.'),'상품 데이터베이스와 현재 사진의 표시가 달라요.');
assert.equal(normalizeText('등록한 우유의 함유 표시가 있어요. 땅콩은 확인하기 어려워요.'),'등록한 우유의 함유 표시가 있어요. 땅콩은 확인하기 어려워요.');
console.log(JSON.stringify({passed:true,checks:5,scope:'Pronunciation-only transformation; original result JSON and screen text are unchanged.'}));
