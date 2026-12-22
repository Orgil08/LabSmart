// Exercise the two browser scripts against the real HTML ids and a minimal DOM.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const read = name => fs.readFileSync(__dirname+'/static/'+name,'utf8');
const ids = new Map();
for(const [,key] of read('index.html').matchAll(/\bid="([^"]+)"/g)){
  assert(!ids.has(key),'duplicate id: '+key);
  ids.set(key,{value:'',addEventListener(){},replaceChildren(){this.innerHTML=''}});
}
const document = {
  documentElement:{classList:{toggle(){}}},
  addEventListener(){},querySelectorAll(){return []},
  querySelector(key){assert(ids.has(key.slice(1)),key);return ids.get(key.slice(1))}
};
const sandbox = vm.createContext({document,assert,console,navigator:{},localStorage:{getItem(){}},
  setInterval(){},addEventListener(){},location:{hash:''},fetch:()=>new Promise(()=>{})});
const run=code=>vm.runInContext(code,sandbox);
run(read('app.js'));
run(read('workspace.js'));
async function check(){
  run(`user={role:'student'};api=async()=>[{name:'Meter',code:'LAB-010',status:'available',id:1}]`);
  await run("lookupQr('LAB-01')");
  assert(!ids.get('qrResult').innerHTML.includes('data-borrow'));
  await run("lookupQr('LAB-010')");
  assert(ids.get('qrResult').innerHTML.includes('data-borrow'));
  await run("activeRequest={name:'Other',id:3};lookupQr('LAB-010')");
  assert(!ids.get('qrResult').innerHTML.includes('data-borrow'));
  run(`demandRows=Array.from({length:25},(_,i)=>({equipment_name:'Meter '+i,course:'A',lab_no:'B',start_at:new Date(),processed_qty:2,free_at_start:3,status:'low'}));renderDemand()`);
  assert.equal(ids.get('pageDemand').textContent,'1 / 3 · 25 үр дүн');
  ids.get('nextDemand').onclick();ids.get('nextDemand').onclick();
  assert.equal(ids.get('nextDemand').disabled,true);
  assert.equal((ids.get('demandGrid').innerHTML.match(/<article/g)||[]).length,1);
  ids.get('focusDemand').value='Meter 12';ids.get('focusDemand').oninput();
  assert.equal(ids.get('pageDemand').textContent,'1 / 1 · 1 үр дүн');
  run(`slots=[{id:1,course:'A',lab_no:'B',start_at:new Date(Date.now()+86400000),end_at:new Date(Date.now()+90000000)}];drawSchedule()`);
  assert(ids.get('scheduleRows').innerHTML.includes('data-book'));
  assert(!ids.get('scheduleRows').innerHTML.includes('data-cancel-slot'));
  run("user.role='admin';drawSchedule()");
  assert(ids.get('scheduleRows').innerHTML.includes('data-cancel-slot'));
  assert.equal(run("stockQuery('Маргааш 14 цагт 3 ширхэг мультиметр сул уу?', ['Мультиметр']).qty"),3);
  console.log('UI logic OK');
}
check().catch(e=>{console.error(e);process.exitCode=1});
