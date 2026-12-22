'use strict';
let slots = [], demandRows = [], demandPage = 0;
const localStamp = value => {
  const d = new Date(value);
  return new Date(+d - d.getTimezoneOffset()*60000).toISOString().slice(0,16);
};
const shortDay = d => localStamp(d).slice(0,10);
const workBox = $('#workBox');
function box(title, markup){
  $('#workTitle').textContent=title;
  $('#workBody').innerHTML=markup;
  $('#workError').textContent='';
  if(!workBox.open)workBox.showModal();
}
function failure(err){
  if(workBox.open)$('#workError').textContent=err.message;
  else toast(err.message,'error','Алдаа');
}
function submitBox(callback){
  $('#workBody form').onsubmit=async e=>{
    e.preventDefault();
    const btn=e.submitter;
    if(btn)btn.disabled=true;
    try{await callback(Object.fromEntries(new FormData(e.target)));workBox.close();}
    catch(err){failure(err)}
    finally{if(btn)btn.disabled=false;}
  };
}
const empty = '<p>Мэдээлэл алга.</p>';
const rowsHtml = items=>items.map(([heading,detail])=>`<div class="line"><b>${esc(heading)}</b><small>${esc(detail)}</small></div>`).join('')||empty;
async function loadSchedule(){
  try{slots=await api('/sessions');drawSchedule();}
  catch(e){showPageError('schedule',e.message)}
}
function drawSchedule(){
  const day=$('#day').value, now=Date.now(), professional=canView('operations');
  const filtered=slots.filter(s=>day?shortDay(s.start_at)===day:Date.parse(s.end_at)>now);
  const base=day?new Date(day+'T12:00'):new Date();
  $('#week').innerHTML=Array.from({length:7},(_,i)=>{
    const d=new Date(base);d.setDate(d.getDate()+i);
    const key=shortDay(d),n=slots.filter(s=>shortDay(s.start_at)===key).length;
    return `<button data-day="${key}" class="${day===key?'chosen':''}"><small>${key.slice(5).replace('-','/')}</small><b>${n}</b></button>`;
  }).join('');
  $('#scheduleRows').innerHTML=filtered.map(s=>{
    const upcoming=Date.parse(s.start_at)>now, ended=Date.parse(s.end_at)<=now;
    const state=ended?'Дууссан':upcoming?'Төлөвлөсөн':'Явагдаж байна';
    return `<tr><td>${esc(s.course)}</td><td>${esc(s.lab_no)}</td><td>${fmtDate(s.start_at)}<br>→ ${fmtDate(s.end_at)}</td><td>${s.planned_students}</td><td>${s.planned_teams}</td><td><span class="status-pill status-info">${state}</span></td><td>${upcoming?`<button class="row-button" data-book="${s.id}">Захиалах</button>${professional?`<button class="row-button" data-slot="${s.id}">Засах</button><button class="row-button" data-cancel-slot="${s.id}">Цуцлах</button>`:''}`:'—'}</td></tr>`;
  }).join('');
  $('#scheduleEmpty').hidden=!!filtered.length;
}
$('#day').onchange=drawSchedule;
$('#allDays').onclick=()=>{$('#day').value='';drawSchedule()};
$('#week').onclick=e=>{const day=e.target.closest('button')?.dataset.day;if(day){$('#day').value=day;drawSchedule()}};
$('#scheduleRows').onclick=e=>{
  const {slot,book,cancelSlot}=e.target.dataset;
  if(book)openRequestDialog('',Number(book));
  if(slot)editSlot(slots.find(s=>s.id===Number(slot)));
  if(cancelSlot){
    box('Хичээлийг цуцлах уу?',`<form><p>${esc(slots.find(s=>s.id===Number(cancelSlot)).course)}</p><button class="primary-button">Цуцлахыг батлах</button></form>`);
    submitBox(async()=>{await api('/sessions/'+cancelSlot+'/cancel','POST');await loadSchedule()});
  }
};
function editSlot(s={}){
  const field=(key,label,type='text',def='')=>`<label>${label}<input name="${key}" type="${type}" required ${type==='number'?'min="1"':''} value="${esc(s[key]&&type==='datetime-local'?localStamp(s[key]):s[key]??def)}"></label>`;
  box(s.id?'Хуваарь засах':'Шинэ хичээл',`<form class="stack-form">
    ${field('course','Хичээл')}${field('lab_no','Өрөө')}
    ${field('start_at','Эхлэх','datetime-local')}${field('end_at','Дуусах','datetime-local')}
    ${field('semester_week','Улирлын долоо хоног','number',1)}
    ${field('planned_students','Оюутан','number',24)}${field('planned_teams','Баг','number',8)}
    <button class="primary-button">Хадгалах</button></form>`);
  submitBox(async data=>{
    for(const k of ['start_at','end_at'])data[k]=new Date(data[k]).toISOString();
    await api('/sessions'+(s.id?'/'+s.id:''),s.id?'PUT':'POST',data);
    $('#day').value=shortDay(data.start_at);await loadSchedule();
  });
}
$('#addSlot').onclick=()=>editSlot();
function encodeFile(file){
  if(!file?.size)return '';
  if(file.size>1050000)throw Error('1 МБ хүртэлх файл сонгоно уу.');
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result.split(',')[1]);
    reader.onerror=()=>reject(Error('Файл уншихад алдаа гарлаа.'));
    reader.readAsDataURL(file);
  });
}
$('#importSlots').onchange=async e=>{
  const file=e.target.files[0];e.target.value='';if(!file)return;
  try{
    const xlsx=await encodeFile(file);
    box('Хуваарь импортлох',`<form><p>${esc(file.name)} · 200 хүртэлх шинэ хичээл. Цаг давхардвал бүх мөрийг буцаана.</p><button class="primary-button">Оруулах</button></form>`);
    submitBox(async()=>{await api('/sessions','POST',{xlsx,offset:-new Date().getTimezoneOffset()});$('#day').value='';await loadSchedule()});
  }catch(err){failure(err)}
};
function renderDemand(){
  const key=$('#focusDemand').value.toLowerCase().trim();
  const rows=demandRows.filter(p=>(!$('#onlyShort').checked||p.status==='warning')&&
    [p.equipment_name,p.course,p.lab_no].join(' ').toLowerCase().includes(key));
  const total=Math.max(1,Math.ceil(rows.length/12));
  demandPage=Math.max(0,Math.min(total-1,demandPage));
  $('#pageDemand').textContent=`${demandPage+1} / ${total} · ${rows.length} үр дүн`;
  $('#prevDemand').disabled=!demandPage;
  $('#nextDemand').disabled=demandPage===total-1;
  paintDemand(rows.slice(demandPage*12,demandPage*12+12));
}
$('#focusDemand').oninput=$('#onlyShort').onchange=()=>{demandPage=0;renderDemand()};
$('#prevDemand').onclick=()=>{demandPage--;renderDemand()};
$('#nextDemand').onclick=()=>{demandPage++;renderDemand()};
$('#compare').onclick=async()=>{
  try{box('Таамаг / Бодит хүсэлт',rowsHtml((await api('/comparison')).map(r=>[r.course+' · '+r.equipment_name,`${r.session_date} · ${r.forecast} / ${r.actual} ширхэг`])))}
  catch(e){failure(e)}
};
$('#printReport').onclick=()=>window.print();
let tileView=localStorage.getItem('tiles')==='1';
function renderTiles(){
  $('#equipmentRows').closest('.table-wrap').hidden=tileView;
  $('#equipmentCards').hidden=!tileView;
  $('#viewMode').textContent=tileView?'☰ Хүснэгт':'▦ Карт';
  $('#equipmentCards').innerHTML=tileView?equipment.map(x=>`<button class="tile" data-detail-equipment="${x.id}"><small>${esc(x.code)} · ${esc(x.location)}</small><b>${esc(x.name)}</b>${statusPill(x.status)}</button>`).join(''):'';
}
$('#viewMode').onclick=()=>{tileView=!tileView;localStorage.setItem('tiles',Number(tileView));renderTiles()};
$('#byRoom').onclick=()=>{
  const rooms=new Map();
  for(const x of equipment){if(!rooms.has(x.location))rooms.set(x.location,[]);rooms.get(x.location).push(x)}
  box('Байршил · Шүүсэн нөөц',[...rooms].map(([k,list])=>`<h3>${esc(k)}</h3>${rowsHtml(list.map(x=>[x.code+' · '+x.name,STATUS[x.status]?.[0]]))}`).join('')||empty);
};
$('#showHealth').onclick=async()=>{
  try{
    const items=await api('/health-scores');
    box('Үзлэгийн дараалал','<p>Оноо бага байх тусам түрүүлж шалгана. Төлөв, олголт, засвар, гэмтлийн тоонд суурилсан дүрэм.</p>'+rowsHtml(items.sort((a,b)=>a.score-b.score).map(x=>[x.score+'/100 · '+x.code+' '+x.name,`Олголт ${x.uses} · Засвар ${x.repairs} · Мэдээлсэн ${x.reports}`])));
  }catch(e){failure(e)}
};
function assetTools(x){
  const target=$('#detailActions');
  const button=(text,fn)=>{const b=document.createElement('button');b.className='secondary-button';b.textContent=text;b.onclick=fn;target.append(b)};
  button('Гэмтэл мэдээлэх',()=>{
    closeDialog('equipmentDetailDialog');
    box(x.code,`<form class="stack-form"><label>Гэмтлийн тайлбар<textarea name="note" maxlength="500" required></textarea></label><label>Зураг · 1 МБ<input type="file" name="photo" accept="image/png,image/jpeg,image/webp"></label><button class="primary-button">Илгээх</button></form>`);
    submitBox(async data=>{await api('/damage','POST',{id:x.id,note:data.note,photo:await encodeFile(data.photo)})});
  });
  if(canView('operations'))button('QR шошго',()=>{
    closeDialog('equipmentDetailDialog');
    box(x.code,`<img class="labelQR" src="/api/label/${x.id}" alt="QR"><p>${esc(x.name)}</p><button class="primary-button" id="printQR">Хэвлэх</button>`);
    $('#printQR').onclick=()=>window.print();
  });
}
$('#damageList').onclick=async()=>{
  try{box('Гэмтлийн бүртгэл',(await api('/damage')).map(d=>`<div class="line"><b>${esc(d.code)} · ${esc(d.created_at)}</b><p>${esc(d.note)}</p>${d.photo?`<img loading="lazy" class="damage" src="/api/damage-photo/${d.id}" alt="Гэмтэл">`:''}</div>`).join('')||empty)}
  catch(e){failure(e)}
};
function countButton(x){
  const b=document.createElement('button');b.className='secondary-button';b.textContent='Тооллогод бүртгэх';
  b.onclick=async()=>{try{await api('/count','POST',{code:x.code});b.disabled=true;b.textContent='✓ Бүртгэлээ'}catch(e){failure(e)}};
  $('#qrResult').append(b);
}
async function qrDetector(){
  try{
    if(window.BarcodeDetector&&(await BarcodeDetector.getSupportedFormats()).includes('qr_code'))return new BarcodeDetector({formats:['qr_code']});
  }catch{}
  if(!window.jsQR){
    const ok=await new Promise(resolve=>{
      const s=document.createElement('script');s.src='/scanner.js';s.onload=()=>resolve(true);s.onerror=()=>resolve(false);document.head.append(s);
    });
    if(!ok||!window.jsQR)return null;
  }
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true});
  let last=0;
  return {detect(video){
    if(performance.now()-last<180||!video.videoWidth)return [];
    last=performance.now();canvas.width=Math.min(640,video.videoWidth);
    canvas.height=Math.round(canvas.width*video.videoHeight/video.videoWidth);
    ctx.drawImage(video,0,0,canvas.width,canvas.height);
    const q=window.jsQR(ctx.getImageData(0,0,canvas.width,canvas.height).data,canvas.width,canvas.height);
    return q?[{rawValue:q.data}]:[];
  }};
}
function searchAll(){
  if(!user||workBox.open)return;
  box('Хайлт','<input id="allSearch" type="search" placeholder="Хуудас, төхөөрөмж, өрөө" aria-label="Хайлт"><div id="found"></div>');
  const f=$('#allSearch');f.focus();let version=0;
  f.oninput=async()=>{
    const q=f.value.trim().toLowerCase(),v=++version;
    const links=Object.entries(PAGE_NAMES).filter(([k,name])=>canView(k)&&name.toLowerCase().includes(q));
    $('#found').innerHTML=links.map(([k,name])=>`<button class="line" data-nav="${k}">${esc(name)}</button>`).join('');
    if(q)try{
      const items=await api('/equipment?q='+encodeURIComponent(q));
      if(version===v&&workBox.open&&$('#allSearch')===f)$('#found').insertAdjacentHTML('beforeend',items.slice(0,25).map(x=>`<button class="line" data-detail-equipment="${x.id}">${esc(x.code)} · ${esc(x.name)}</button>`).join(''));
    }catch(e){failure(e)}
  };
  $('#found').onclick=e=>{if(e.target.closest('button'))workBox.close()};
  f.oninput();
}
$('#palette').onclick=searchAll;
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();searchAll()}});
const root=document.documentElement;
root.classList.toggle('light',localStorage.getItem('theme')==='light');
$('#themeSwitch').onclick=()=>localStorage.setItem('theme',root.classList.toggle('light')?'light':'dark');
setInterval(()=>{
  if(!user||document.hidden||$('#appView').hidden||$('dialog[open]'))return;
  loadNotifications();
  if(currentRoute==='dashboard')loadDashboard();
  if(currentRoute==='schedule')loadSchedule();
  if(currentRoute==='requests')loadRequests();
},45000);
const mailMatch=location.hash.match(/^#(verify|reset)=([\w-]{43})$/);
if(!mailMatch)bootstrap();
if(mailMatch){
  showAuth('login');
  history.replaceState({},'',location.pathname);
  const reset=mailMatch[1]==='reset';
  box(reset?'Нууц үг шинэчлэх':'И-мэйл батлах',`<form class="stack-form">${reset?'<label>Шинэ нууц үг<input name="password" type="password" autocomplete="new-password" minlength="8" maxlength="128" required></label>':''}<button class="primary-button">Батлах</button></form>`);
  submitBox(async data=>{await api('/mail-confirm','POST',{...data,token:mailMatch[2]});location.reload()});
}
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});

// Read-only Mongolian availability queries. Show the interpreted interval explicitly.
function stockQuery(text,names){
  const q=text.toLowerCase();
  const name=names.sort((a,b)=>b.length-a.length).find(n=>q.includes(n.toLowerCase()));
  if(!name)throw Error('Каталог дахь төхөөрөмжийн нэрийг бүтнээр нь бичнэ үү.');
  const when=new Date();
  const date=q.match(/\b(\d{4})-(\d\d)-(\d\d)\b/);
  if(date)when.setFullYear(+date[1],+date[2]-1,+date[3]);
  else if(q.includes('маргааш'))when.setDate(when.getDate()+1);
  const at=q.match(/(?:^|\s)(\d{1,2})(?::(\d\d)|\s*цаг)/);
  if(at){
    if(+at[1]>23||Number(at[2]||0)>59)throw Error('Цаг буруу байна.');
    when.setHours(+at[1],+(at[2]||0),0,0);
  }
  if(date&&shortDay(when)!==date[0])throw Error('Огноо буруу байна.');
  const qty=Number(q.match(/(\d+)\s*(?:ширхэг|ш\b)/)?.[1]||1);
  return {name,qty,start:when.toISOString(),end:new Date(+when+3600000).toISOString()};
}
$('#askStock').onsubmit=async e=>{
  e.preventDefault();
  const output=$('#stockAnswer');
  output.textContent='Нөөц шалгаж байна…';
  try{
    const items=await api('/equipment');
    const {name,start,end,qty}=stockQuery($('#stockQuestion').value,[...new Set(items.map(x=>x.name))]);
    const {free}=await api('/availability?'+new URLSearchParams({name,start,end}));
    output.textContent=`${name} · ${fmtDate(start)}-аас 1 цагт ${free} ширхэг сул байх төлөвтэй. ${free>=qty?'Хүрэлцэнэ.':(qty-free)+' ширхэг дутна.'} Захиалга үүсгээгүй.`;
  }catch(err){output.textContent=err.message}
};
$('#procurement').onclick=async()=>{
  try{
    const need=new Map();
    for(const p of await api('/predictions')){
      const missing=p.processed_qty-p.free_at_start;
      if(missing>(need.get(p.equipment_name)?.missing||0))need.set(p.equipment_name,{missing,when:p.start_at});
    }
    box('Нэмэлт нөөц','<p>Төхөөрөмж тус бүрээр нэг хичээл дээр гарах хамгийн их дутагдал. Худалдан авахаас өмнө бусад өрөөний нөөцийг шалгана уу.</p>'+rowsHtml([...need].map(([name,p])=>[name+' · +'+p.missing,fmtDate(p.when)])));
  }catch(e){failure(e)}
};
