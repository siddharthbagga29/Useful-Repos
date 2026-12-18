const fs=require('fs');
const src=fs.readFileSync('/home/user/Useful-Repos/positioning-system/apps-script/PositioningOS.gs','utf8');
const HDR_LOG=['Run ID','Timestamp','Module','Action','Result','Items','Source URL','Duration (s)','Notes'];
const HDR_ESC=['Escalation ID','Raised','Severity','Category','What happened','Why it needs you','Suggested action','Source URL','Status','Resolved','Notes'];

// 14 identical "Agent memory unreadable" rows + 1 distinct, exactly like the real sheet
const escRows=[HDR_ESC];
for(let i=0;i<14;i++) escRows.push([`E${i}`, new Date().toISOString(),'HIGH','Agent memory unreadable',
  'The Agent Memory tab could not be read.','Change detection is off today.','Re-run selftest.py','','OPEN','','']);
escRows.push(['E99', new Date().toISOString(),'HIGH','Scraper crashed','Playwright raised before any source.','No change detection ran.','playwright install chromium','','OPEN','','']);

const tabs={'Agent Log':{rows:[HDR_LOG,['R1',new Date().toISOString(),'census','CBP','OK',95,'',1,'']]},
  'Escalations':{rows:escRows},'People CRM':{rows:[['a','Name']]},'Target Companies':{rows:[['a','Name']]},
  'Investment Research':{rows:[['Research ID']]},'Opportunities':{rows:[['a','b','c','d','e','f','g','h','i','j','k','l','Status']]},'Dashboard':{rows:[['x']]}};
const tab=(n)=>{if(!tabs[n])tabs[n]={rows:[]};return tabs[n];};
const sheetObj=(n)=>({getLastRow:()=>tab(n).rows.length,getLastColumn:()=>Math.max(...tab(n).rows.map(r=>r.length),1),
  getRange:(r,c,nr,nc)=>({getValues:()=>{const o=[];for(let i=0;i<nr;i++){const row=tab(n).rows[r-1+i]||[];const q=[];for(let j=0;j<nc;j++)q.push(row[c-1+j]===undefined?'':row[c-1+j]);o.push(q);}return o;},setValues:()=>{},setValue:()=>{},setFormula:()=>{},getFormula:()=>''}),
  appendRow:(r)=>tab(n).rows.push(r.slice()),getName:()=>n,setFrozenRows:()=>{},autoResizeColumns:()=>{}});
global.SpreadsheetApp={openById:()=>({getSpreadsheetTimeZone:()=>'America/New_York',getSheetByName:(n)=>tabs[n]?sheetObj(n):null,insertSheet:(n)=>{tab(n);return sheetObj(n);},getUrl:()=>'https://sheet'})};
global.PropertiesService={getScriptProperties:()=>({getProperty:()=>null,setProperty:()=>{}})};
global.Utilities={formatDate:(d,tz,f)=>'2026-12-17',getUuid:()=>'abcdef012345'};
global.Logger={log:()=>{}}; global.Session={getActiveUser:()=>({getEmail:()=>'u@e.com'})};
let mail=null; global.MailApp={sendEmail:(o)=>{mail=o;}};
global.ScriptApp={newTrigger:()=>({timeBased:()=>({atHour:()=>({everyDays:()=>({create:()=>{}})})})}),getProjectTriggers:()=>[]};
global.ContentService={createTextOutput:(t)=>({setMimeType:()=>t}),MimeType:{JSON:'json'}};
global.UrlFetchApp={fetch:()=>({getResponseCode:()=>200,getContentText:()=>'{}',getAllHeaders:()=>({})})};
(0,eval)(src+'\n;globalThis.__e=emailDailyReport;');
global.__e();

let pass=0,fail=0;
const check=(n,c,x)=>{c?(pass++,console.log('  PASS  '+n)):(fail++,console.log('  FAIL  '+n+(x?'  '+x:'')));};
const body=mail?mail.htmlBody:'';
const occurrences=(body.match(/Agent Memory tab could not be read/g)||[]).length;
const sect=body.slice(body.indexOf('Needs a decision from you'));
check('15 open rows collapse to 2 bullets', (sect.match(/<li>/g)||[]).length===2, 'li='+(sect.match(/<li>/g)||[]).length);
check('the repeated fault appears once', occurrences===1, 'appeared '+occurrences+' times');
check('repeat count is shown', /still open after 14 runs/.test(body), body.slice(body.indexOf('Agent memory'),body.indexOf('Agent memory')+180));
check('the distinct fault survives', /Scraper crashed/.test(body));
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail?1:0);
