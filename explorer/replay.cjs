// Public display tests use deterministic invented events, never a private session.
const fs=require('node:fs'), path=require('node:path'),os=require('node:os');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'report-'));
const filename=path.join(tmp,'report.html');
const start=1777947300,end=start+19959;
const names={S:'Speech',R:'Recording',U:'Interface',G:'Knowledge',P:'Project & CI'};
const cat=i=>Object.keys(names)[i%5];
const commits=Array.from({length:263},(_,i)=>[start+100+Math.floor(i*75.3),cat(i),'0123456','Keep the new time control aligned with the current change.']);
const milestones=Array.from({length:37},(_,i)=>[start+Math.floor(i*(end-start)/36),cat(i),i%7===0?'Failure':'Change',
 'Synthetic checkpoint '+i,'Timeline display test with sample data. These times and milestones are for testing the user interface.']);
const runs=Array.from({length:743},(_,i)=>[start+85+i*25,start+122+i*25,['success','failure','cancelled'][i%3],i+1,'sample',1]);
const highlights=milestones.slice(2,5).map(([t,k,s,l,text])=>[t,s,l,text]);
const data={start,end,names,commits,milestones,runs,highlights};
fs.writeFileSync(filename,fs.readFileSync('explorer/report.html','utf8').replace('@@DATA@@',JSON.stringify(data).replaceAll('<','\\u003c')));
fs.mkdirSync('explorer-previews',{recursive:true});
(async()=>{
 const browser=await chromium.launch();
 const p=await browser.newPage({viewport:{width:1280,height:830},reducedMotion:'reduce'});
 const failures=[];
 p.on('pageerror',e=>{console.error(e);failures.push(e.message)});
 p.setDefaultTimeout(4000);
 const shot=name=>p.screenshot({path:'explorer-previews/'+name+'.png'});
 try{
  await p.goto(pathToFileURL(filename).href);await shot('replay');
  assert.equal(await p.textContent('#count'),'263');
  await p.click('#before');assert.match(await p.textContent('#now'),/35/);
  await p.click('#next');await p.click('#after');
  await p.click('[data-series=S]');assert.equal(await p.textContent('#count'),'53');
  await p.click('[data-series=""]');await p.click('#play');
  await p.getByRole('button',{name:'Pause',exact:true}).click();
  assert.ok(+await p.textContent('#count')<263);
  await p.click('[data-tab="2"]');await p.selectOption('#filter','failure');
  assert.match(await p.textContent('#rowsNote'),/248 results/);
  await p.click('[data-tab="1"]');await p.fill('#query','aligned');
  await p.click('#r8 button');assert.equal(await p.textContent('#count'),'9');
  for(const width of [390,320]){
   await p.setViewportSize({width,height:900});
   await p.reload();await shot('replay-'+width);
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width);
  }
  assert.deepEqual(failures,[]);
 }catch(e){await shot('replay-failure');throw e}
 finally{await browser.close();fs.rmSync(tmp,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
