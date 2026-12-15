(function(){
 'use strict';const el=id=>document.getElementById(id);let view='products',page=1,total=0,overview=null,user=null,selected=null,busy=false,generation=0;
 async function api(path,options={}){const r=await fetch('/api/admin/'+path,options);const data=await r.json();if(!r.ok){const e=Error(typeof data.detail==='string'?data.detail:'요청을 처리하지 못했습니다.');e.status=r.status;throw e;}return data;}
 function status(t){el('admin-status').textContent=t;}
 function lock(value){busy=value;document.querySelectorAll('button,input,textarea').forEach(e=>e.disabled=value);if(!value){el('admin-prev').disabled=page<=1;el('admin-next').disabled=page*4>=total;}}
 function cell(row,text){const td=document.createElement('td');td.textContent=text;row.append(td);return td;}
 function action(row,label,fn){const b=document.createElement('button');b.type='button';b.className='button secondary';b.textContent=label;b.disabled=busy;b.onclick=fn;cell(row,'').append(b);}
 function product(p){selected=p;el('admin-product-title').textContent=p.name;el('admin-product-info').textContent=p.quantity+' · '+(p.manufacturer||p.brand);el('admin-product-evidence').textContent=p.allergy_text||p.precaution_text||p.declarations.map(x=>x.quote).join(' / ')||'등록된 알레르기 표시 원문이 없습니다.';el('admin-product-source').href=p.source.url;el('admin-product-disabled').checked=p.disabled;el('admin-product-note').value=p.admin_note;el('admin-product-status').textContent='';el('admin-product-dialog').showModal();}
 function draw(rows){
  el('admin-table-head').replaceChildren();const tr=document.createElement('tr');const headers=view==='products'?['상품명','용량','상태','관리']:view==='members'?['회원','권한','상태','관리']:['날짜','분석 경로','완료·실패 / 건수','평균 시간'];
  for(const h of headers){const th=document.createElement('th');th.scope='col';th.textContent=h;tr.append(th);}el('admin-table-head').append(tr);el('admin-table-body').replaceChildren();
  for(const item of rows){const row=document.createElement('tr');if(view==='products'){cell(row,item.name);cell(row,item.quantity);cell(row,item.disabled?'안내 보류':'사용 중');action(row,'검토',()=>product(item));}
   else if(view==='members'){cell(row,item.display_name+' · '+item.username);cell(row,item.role==='admin'?'관리자':'일반 회원');cell(row,item.disabled?'이용 정지':'이용 가능');if(item.id===user.id)cell(row,'현재 계정');else action(row,item.disabled?'이용 재개':'이용 정지',async()=>{if(busy)return;lock(true);try{await api('members/'+item.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({disabled:!item.disabled})});await load();status('회원 이용 상태를 변경했습니다.');}catch(e){status(e.message);}finally{lock(false);}});}
   else{cell(row,item.day);cell(row,({catalog:'상품 DB',label:'표시 분석',capture_request:'추가 촬영 요청',unavailable:'오류'})[item.source]||item.source);cell(row,(item.status==='complete'?'완료':'실패')+' / '+item.count+'건');cell(row,item.average_seconds+'초');}el('admin-table-body').append(row);
  }
  el('admin-position').textContent=page+' / '+Math.max(1,Math.ceil(total/4))+' · '+total+'건';el('admin-prev').disabled=page<=1;el('admin-next').disabled=page*4>=total;
 }
 async function load(){
  const current=++generation;
  try{const next=await api('overview');if(current!==generation)return;overview=next;el('admin-overview').textContent='상품 '+overview.products+'개 · 사용 중 '+overview.active_products+'개 · 회원 '+overview.members+'명 · 정지 '+overview.disabled_members+'명';
   const labels={products:'상품 목록',members:'회원 목록',analyses:'분석 집계'};el('admin-caption').textContent=labels[view];el('admin-search-row').hidden=view==='analyses';
   if(view==='analyses'){total=overview.analysis_totals.length;draw(overview.analysis_totals.slice((page-1)*4,page*4));el('admin-scope').textContent=overview.analytics_scope;}
   else{const data=await api(view+'?page='+page+'&q='+encodeURIComponent(el('admin-query').value));if(current!==generation)return;total=data.total;draw(data.items);el('admin-scope').textContent=view==='products'?'검토 상태·보류 여부·관리 메모를 관리합니다. 상품 표시 원문과 출처는 보존합니다.':'회원 이용 정지와 재개를 관리합니다. 비밀번호·사진·알레르기 프로필은 목록에 표시하지 않습니다.';}
  }catch(e){status(e.message);if(e.status===401||e.status===403){el('admin-content').hidden=true;el('admin-login').hidden=false;}}
 }
 for(const name of ['products','members','analyses'])el('admin-'+name).onclick=()=>{view=name;page=1;el('admin-query').value='';for(const n of ['products','members','analyses']){el('admin-'+n).setAttribute('aria-pressed',String(n===name));el('admin-'+n).className='button '+(n===name?'primary':'secondary');}load();};
 el('admin-search').onclick=()=>{page=1;load();};el('admin-query').onkeydown=e=>{if(e.key==='Enter'){page=1;load();}};el('admin-prev').onclick=()=>{page--;load();};el('admin-next').onclick=()=>{page++;load();};el('admin-product-close').onclick=()=>el('admin-product-dialog').close();
 el('admin-product-save').onclick=async()=>{if(!selected||busy)return;lock(true);try{await api('products/'+selected.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({disabled:el('admin-product-disabled').checked,note:el('admin-product-note').value})});el('admin-product-dialog').close();await load();status('상품 검토 상태를 저장했습니다.');}catch(e){el('admin-product-status').textContent=e.message;}finally{lock(false);}};
 fetch('/api/account/me').then(r=>r.json()).then(async data=>{user=data.user;if(!user||user.role!=='admin'){status('관리자 계정으로 로그인해 주세요.');el('admin-login').hidden=false;return;}el('admin-content').hidden=false;status('관리자 권한으로 접속했습니다.');await load();}).catch(()=>status('관리 서버에 연결하지 못했습니다.'));
})();
