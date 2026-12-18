const fs=require('fs');
const src=fs.readFileSync('/home/user/Useful-Repos/positioning-system/apps-script/PositioningOS.gs','utf8');

function makeEnv(opts){
  const tabs={};
  const tab=(n)=>{ if(!tabs[n]) tabs[n]={rows:[]}; return tabs[n]; };
  (opts.seed||[]).forEach(([n,rows])=>{ tab(n).rows=rows.slice(); });

  const sheetObj=(n)=>({
    getLastRow:()=>tab(n).rows.length,
    getLastColumn:()=>Math.max(...tab(n).rows.map(r=>r.length),1),
    getRange:(r,c,nr,nc)=>({getValues:()=>{
      const out=[];for(let i=0;i<nr;i++){const row=tab(n).rows[r-1+i]||[];const o=[];
      for(let j=0;j<nc;j++)o.push(row[c-1+j]===undefined?'':row[c-1+j]);out.push(o);}return out;},
      setValues:()=>{},setValue:()=>{},setFormula:()=>{},getFormula:()=>'',getA1Notation:()=>''}),
    appendRow:(r)=>tab(n).rows.push(r.slice()),
    getName:()=>n, setFrozenRows:()=>{}, autoResizeColumns:()=>{}, getDataRange:()=>({getValues:()=>tab(n).rows}),
  });

  global.SpreadsheetApp={openById:()=>({
    getSpreadsheetTimeZone:()=>'America/New_York',
    getSheetByName:(n)=>tabs[n]?sheetObj(n):null,
    insertSheet:(n)=>{tab(n);return sheetObj(n);},
    getUrl:()=>'https://sheet',
  })};
  const props={}; Object.assign(props,opts.props||{});
  global.PropertiesService={getScriptProperties:()=>({
    getProperty:(k)=>props[k]===undefined?null:props[k],
    setProperty:(k,v)=>{props[k]=String(v);},
  })};
  global.Utilities={formatDate:(d,tz,f)=>{
      const p=new Date(d);const Y=p.getUTCFullYear(),M=String(p.getUTCMonth()+1).padStart(2,'0'),D=String(p.getUTCDate()).padStart(2,'0');
      if(f==='yyyyMMdd')return `${Y}${M}${D}`; if(f==='yyyy-MM-dd')return `${Y}-${M}-${D}`; return `${Y}-${M}-${D}`;},
    getUuid:()=>'abcdef012345'};
  global.Logger={log:(m)=>{ (global.__logs=global.__logs||[]).push(String(m)); }};
  global.Session={getActiveUser:()=>({getEmail:()=>'user@example.com'})};
  global.MailApp={sendEmail:(o)=>{global.__mail=o;}};
  global.ScriptApp={newTrigger:()=>({timeBased:()=>({atHour:()=>({everyDays:()=>({create:()=>{}})})})}),getProjectTriggers:()=>[]};
  global.ContentService={createTextOutput:(t)=>({setMimeType:()=>t}),MimeType:{JSON:'json'}};
  global.UrlFetchApp={fetch:(u)=>opts.fetch(u)};
  global.__tabs=tabs;
  return tabs;
}

function load(){ (0,eval)(src + '\n;globalThis.__dailyRun=dailyRun_;globalThis.__emailDaily=(typeof emailDailyReport_!=="undefined")?emailDailyReport_:null;'); }

const HDR_LOG=['Run ID','Timestamp','Module','Action','Result','Items','Source URL','Duration (s)','Notes'];
const HDR_ESC=['Escalation ID','Raised','Severity','Category','What happened','Why it needs you','Suggested action','Source URL','Status','Resolved','Notes'];

function edgarBody(st,n){
  const hits=[];
  for(let i=0;i<n;i++) hits.push({_id:`0001-23-00000${st}${i}:primary_doc.xml`,
    _source:{biz_locations:[`Cincinnati, ${st}`],display_names:[`Fund ${st}${i}  (CIK 0000123)`],ciks:['0000000123'],file_date:'2026-12-16'}});
  return JSON.stringify({hits:{hits}});
}
function resp(code,body,loc){return{getResponseCode:()=>code,getContentText:()=>body||'',getAllHeaders:()=>loc?{Location:loc}:{}};}

let pass=0,fail=0;
const check=(name,cond,extra)=>{ if(cond){pass++;console.log('  PASS  '+name);} else {fail++;console.log('  FAIL  '+name+(extra?'  '+extra:''));} };

// ---- T1: census key missing -> named escalation, not a bare FAILED ----
console.log('T1  Census key missing is named');
makeEnv({seed:[['Agent Log',[HDR_LOG]],['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{}, fetch:(u)=> u.indexOf('census.gov')>=0 ? resp(302,'','https://api.census.gov/data/missing_key.html') : resp(200,edgarBody('OH',0))});
load(); global.__dailyRun();
{ const esc=global.__tabs['Escalations'].rows.slice(1);
  const log=global.__tabs['Agent Log'].rows.filter(r=>r[2]==='census');
  check('census logged FAILED', log.length===1 && log[0][4]==='FAILED', JSON.stringify(log[0]));
  check('escalation raised', esc.length===1 && esc[0][3]==='Census key', JSON.stringify(esc.map(e=>e[3])));
  check('says the key is missing', esc.length===1 && /is missing/.test(esc[0][4]), esc[0]&&esc[0][4]);
  check('points at Script Properties', esc.length===1 && /CENSUS_API_KEY/.test(esc[0][6])); }

// ---- T2: Form D writes Opportunities when the laptop is asleep ----
console.log('T2  Form D runs on Google when the laptop is asleep');
makeEnv({seed:[['Agent Log',[HDR_LOG]],['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{CENSUS_API_KEY:'k'}, fetch:(u)=> u.indexOf('census.gov')>=0 ? resp(200,JSON.stringify([['ESTAB','EMP','NAICS2017_LABEL','state','county'],['10','50','Fire protection','39','061']])) : resp(200,edgarBody(u.slice(-2),3))});
load(); global.__dailyRun();
{ const opp=global.__tabs['Opportunities'].rows.slice(1);
  const log=global.__tabs['Agent Log'].rows.filter(r=>r[2]==='edgar');
  check('Opportunities rows written', opp.length===9, 'got '+opp.length);
  check('row names the filing', opp.length>0 && /^New Form D filing: Fund/.test(opp[0][2]), opp[0]&&opp[0][2]);
  check('authorization not cleared', opp.length>0 && opp[0][10]==='No' && opp[0][11]==='No');
  check('edgar logged OK', log.length===1 && log[0][4]==='OK' && log[0][5]===9, JSON.stringify(log[0]));
  check('no fund-close nudge raised', global.__tabs['Escalations'].rows.slice(1).length===0); }

// ---- T3: skip when the laptop already pulled ----
console.log('T3  Google skips Form D the laptop already pulled');
makeEnv({seed:[['Agent Log',[HDR_LOG,['R-LAPTOP',new Date(Date.now()-2*36e5).toISOString(),'edgar','Form D OH/KY/IN','OK',8,'',1,'']]],
  ['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{CENSUS_API_KEY:'k'}, fetch:(u)=> u.indexOf('census.gov')>=0 ? resp(200,JSON.stringify([['ESTAB','EMP','NAICS2017_LABEL','state','county'],['10','50','Fire','39','061']])) : resp(200,edgarBody('OH',3))});
load(); global.__dailyRun();
{ const opp=global.__tabs['Opportunities'].rows.slice(1);
  const log=global.__tabs['Agent Log'].rows.filter(r=>r[2]==='edgar' && r[0].indexOf('AS-')===0);
  check('no duplicate rows', opp.length===0, 'got '+opp.length);
  check('logged as SKIP', log.length===1 && log[0][4]==='SKIP', JSON.stringify(log[0])); }

// ---- T4: index breakage writes nothing and says so ----
console.log('T4  Renamed location field writes nothing and says why');
makeEnv({seed:[['Agent Log',[HDR_LOG]],['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{CENSUS_API_KEY:'k'}, fetch:(u)=> u.indexOf('census.gov')>=0 ? resp(200,JSON.stringify([['ESTAB','EMP','NAICS2017_LABEL','state','county'],['10','50','Fire','39','061']]))
    : resp(200,JSON.stringify({hits:{hits:[{_id:'0001-23-000001:p.xml',_source:{display_names:['Fund X  (CIK 0000123)'],ciks:['0000000123'],file_date:'2026-12-16'}}]}}))});
load(); global.__dailyRun();
{ const opp=global.__tabs['Opportunities'].rows.slice(1);
  const esc=global.__tabs['Escalations'].rows.slice(1);
  check('no filings written', opp.length===0, 'got '+opp.length);
  check('HIGH escalation raised', esc.length===1 && esc[0][2]==='HIGH' && esc[0][3]==='Form D screening disabled', JSON.stringify(esc.map(e=>e[3]))); }

// ---- T5: a key with a trailing newline is trimmed, not reported as invalid ----
console.log('T5  Whitespace in the stored key is trimmed');
let seenUrl='';
makeEnv({seed:[['Agent Log',[HDR_LOG]],['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{CENSUS_API_KEY:'  4995abcdef0123456789abcdef0123456789abcd\n  '},
  fetch:(u)=>{ if(u.indexOf('census.gov')>=0){ seenUrl=u; return resp(200,JSON.stringify([['ESTAB','EMP','NAICS2017_LABEL','state','county'],['10','50','Fire','39','061']])); } return resp(200,edgarBody('OH',0)); }});
load(); global.__dailyRun();
{ const log=global.__tabs['Agent Log'].rows.filter(r=>r[2]==='census');
  check('no stray whitespace in the request', /key=4995abcdef0123456789abcdef0123456789abcd$/.test(seenUrl), seenUrl.slice(-60));
  check('census succeeded', log.length===1 && log[0][4]==='OK', JSON.stringify(log[0]));
  check('no key escalation raised', global.__tabs['Escalations'].rows.slice(1).filter(e=>e[3]==='Census key').length===0); }

// ---- T6: a wrong key reports its shape, never its value ----
console.log('T6  A rejected key reports its shape, not its value');
makeEnv({seed:[['Agent Log',[HDR_LOG]],['Escalations',[HDR_ESC]],['Investment Research',[['Research ID','Date']]],['Opportunities',[['a','b','c','d','e','f','g','h','i','j','k','l','m','n']]],['Dashboard',[['x']]]],
  props:{CENSUS_API_KEY:'4995deadbeef'},
  fetch:(u)=> u.indexOf('census.gov')>=0 ? resp(302,'','https://api.census.gov/data/invalid_key.html') : resp(200,edgarBody('OH',0))});
load(); global.__dailyRun();
{ const esc=global.__tabs['Escalations'].rows.slice(1).filter(e=>e[3]==='Census key');
  check('escalation raised and says invalid', esc.length===1 && /is invalid/.test(esc[0][4]), esc[0]&&esc[0][4]);
  check('notes give the length', esc.length===1 && /12 chars/.test(esc[0][10]), esc[0]&&esc[0][10]);
  check('notes do NOT contain the key', esc.length===1 && esc[0][10].indexOf('deadbeef')<0, esc[0]&&esc[0][10]);
  check('notes explain 40 hex', esc.length===1 && /40 hex characters/.test(esc[0][10])); }

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail?1:0);
