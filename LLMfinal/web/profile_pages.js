/* Keep profile editing within a single viewport, with accessible tabs. */
(function(root){
 'use strict';
 root.addEventListener('eyes-ready',()=>{
  const el=id=>document.getElementById(id),dialog=el('profile-dialog'),fields=el('profile-fields');
  const tabs=document.createElement('div');tabs.className='profile-tabs';tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','프로필 설정 항목');
  const definitions=[['allergens','알레르기'],['food','기피·당류'],['voice','음성·이름']];
  const panels=definitions.map(([id,title])=>{
   const panel=document.createElement('section');panel.id='profile-page-'+id;panel.className='profile-page';panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby','profile-tab-'+id);
   const button=document.createElement('button');button.id='profile-tab-'+id;button.type='button';button.className='button secondary';button.textContent=title;button.setAttribute('role','tab');button.setAttribute('aria-controls',panel.id);tabs.append(button);
   return panel;
  });
  const status=el('profile-save-status'),save=el('profile-register'),voice=el('voice-profile-open');
  panels[0].append(fields.querySelector('fieldset'));
  panels[1].append(fields.querySelector('label[for="avoid"]'),el('avoid'),fields.querySelector('.sugar-choice'));
  panels[2].append(fields.querySelector('label[for="profile-display-name"]'),el('profile-display-name'),fields.querySelector('.profile-preferences'));
  fields.replaceChildren(...panels);dialog.insertBefore(tabs,fields);
  const footer=document.createElement('div');footer.className='profile-editor-actions';footer.append(voice,save);dialog.append(status,footer);
  function select(index,focus=false,announce=false){
   panels.forEach((panel,i)=>{panel.hidden=i!==index;const button=tabs.children[i];button.setAttribute('aria-selected',String(i===index));button.tabIndex=i===index?0:-1;button.classList.toggle('primary',i===index);button.classList.toggle('secondary',i!==index);});
   if(focus)tabs.children[index].focus();
   if(announce&&el('auto-voice').checked)root.EyesApp.speakText(definitions[index][1]+' 설정입니다. '+['해당 알레르기 항목을 눌러 선택해 주세요. 다시 누르면 선택을 해제해요.','기피 성분 입력칸을 눌러 성분을 쉼표로 구분해 입력해 주세요. 당류 확인을 선택하면 기준값도 입력할 수 있어요.','설명 길이 목록과 이름 입력칸을 눌러 바꿀 수 있어요. 안내 방식은 화면 위쪽 버튼에서 변경할 수 있어요.'][index]+' '+(root.EyesAccess?.controls(['profile-register','voice-profile-open','profile-dialog-close'])||''));
  }
  Array.from(tabs.children).forEach((button,i)=>{
   button.onclick=()=>select(i,false,true);
   button.onkeydown=event=>{let next;if(event.key==='ArrowRight')next=(i+1)%3;else if(event.key==='ArrowLeft')next=(i+2)%3;else if(event.key==='Home')next=0;else if(event.key==='End')next=2;else return;event.preventDefault();select(next,true,true);};
  });
  new MutationObserver(()=>{if(dialog.open){select(0);tabs.children[0].focus();}}).observe(dialog,{attributes:true,attributeFilter:['open']});
  select(0);root.EyesProfilePages={select};
 });
})(window);
