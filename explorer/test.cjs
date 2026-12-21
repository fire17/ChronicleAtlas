const {chromium}=require('playwright');
const {spawn,execFileSync}=require('node:child_process');
const {once}=require('node:events');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'river-'));
const db=path.join(tmp,'river.db'),file=path.join(tmp,'map.html');
const cmd=(entry,...args)=>execFileSync('python3',['-B','-m',entry,db,...args]);
const args=['--zone','Asia/Jerusalem'];
const out='explorer-previews/';
fs.mkdirSync(out,{recursive:true});
(async()=>{
 cmd('explorer.fixture');cmd('explorer',...args,'--export',file);
 const browser=await chromium.launch(),faults=[];
 const child=spawn('python3',['-B','-m','explorer',db,...args],{stdio:['ignore','pipe','inherit']});
 const tab=await browser.newPage({viewport:{width:1440,height:920},reducedMotion:'reduce'});
 tab.setDefaultTimeout(8000);
 const shot=async file=>tab.screenshot({path:out+file+'.png'});
 const act=(k,id='')=>tab.locator('[data-act="'+k+'"]'+(id?'[data-id="'+id+'"]':'')).first().click();
 tab.on('pageerror',e=>{console.error(e);faults.push(e.message)});
 tab.on('request',r=>{if(!/^(file:|http:\/\/127\.0\.0\.1:)/.test(r.url()))faults.push('unexpected host')});
 try{
  const [line]=await once(child.stdout,'data'),url=line.toString().trim();
  assert.equal((await fetch(url+'graph')).status,404);
  assert.equal((await fetch(url+'graph',{headers:{'X-Atlas-Map':'1','Origin':'https://wrong.invalid'}})).status,404);
  await tab.goto(pathToFileURL(file).href);
  await tab.getByText('Snapshot',{exact:true}).waitFor();
  await shot('map');
  await tab.locator('#content .topic').first().click();
  await tab.locator('#paneltop h2').getByText('Restoration',{exact:true}).or(tab.locator('#paneltop h2').filter({hasText:'Restoration'})).first().waitFor();
  await shot('focus');
  await act('route');await act('find');await tab.fill('#query','Wetlands');await tab.press('#query','Enter');
  await tab.locator('.routepath').waitFor();await shot('path');
  await act('home');await act('mode','library');await tab.locator('#folio .pageNote').first().waitFor();
  await act('arrange','topic');await shot('journal');
  await tab.locator('#folio .entryBody').first().click();await act('back');
  await tab.locator('#cardfilter').selectOption('k:action');
  await tab.locator('#content .entry').first().click();await tab.locator('blockquote').first().waitFor();
  await shot('wiki');await act('mode','voices');await act('voice','0');await shot('voices');await act('home');
  await act('find');await tab.fill('#query','מים');await tab.press('#query','Enter');
  assert.match(await tab.locator('figure.selected blockquote').textContent(),/<script>throw 1/);
  await act('home');await act('date');await act('first');
  await tab.locator('.spokenLine').waitFor();await shot('caption');
  await tab.locator('#window').selectOption('60000');await act('play');
  await tab.getByRole('button',{name:'Pause replay'}).click();await act('end');
  await tab.locator('#window').selectOption('0');await act('home');
  for(const w of [1280,390,320]){
   await tab.setViewportSize({width:w,height:w>800?720:812});
   await tab.mouse.move(2,2);await shot('overview-'+w);
   if(w<780)await act('sheet');
   await act('language');await shot('reader-'+w);
   assert(await tab.locator('header').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   assert(await tab.locator('.choices').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
   await act('language');if(w<780)await act('sheet');
   if(w===390){await act('mode','library');await shot('phone-journal');await act('mode','map')}
  }
  await tab.setViewportSize({width:1280,height:800});
  await tab.goto(url);
  await tab.getByText('Live graph',{exact:true}).waitFor();
  await tab.getByText('2,000 excerpts',{exact:false}).first().waitFor();
  cmd('explorer.fixture','--append');
  await tab.getByText('Tributary',{exact:true}).first().waitFor({timeout:15000});
  await tab.getByText('2,001 excerpts',{exact:false}).first().waitFor();
  await shot('updated');assert.deepEqual(faults,[]);
 }catch(e){await shot('failure');throw e}
 finally{child.kill();await browser.close();fs.rmSync(tmp,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
