'use strict';
const {strict:assert}=require('node:assert');
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const dir=fs.mkdtempSync(path.join(process.env.RUNNER_TEMP||os.tmpdir(),'atlas-related-'));
const call=(args,input)=>execFileSync('python3',['-B',...args],{input,stdio:'pipe'});
const dest=path.join(dir,'Related.html');
const unsafe='  טקסט & "רוח" </script><script>window.alarm=42</script>\r\n  ';
function build(){
  const begin=Date.UTC(2026,4,13,20,50);
  const rows=Array.from({length:112},(_,k)=>({
    id:'row-'+k,sessionId:'invented',startedAt:begin+360000*Math.floor(k/2)+15000*(k%2),endAt:begin+360000*Math.floor(k/2)+15000*(k%2)+3000,
    text:['נצא מוקדם כדי לראות את הזריחה על הגבעה.','בדרך חזרה אפשר לעבור ליד המטע ולבדוק את גובה המים.',
        'העלים נשארים רטובים אחרי הגשם.','Maybe we could meet before it gets dark.'][k%4],
    topics:[['Unused metadata']]}));
  rows[1].text=unsafe;
  rows[19].text='عِندَ الْجِسْرِ';
  // Deliberately put one pair close in time. Keep a final unindexed source out of the snapshot.
  rows[2].startedAt=rows[1].startedAt+60000;rows[2].endAt=rows[2].startedAt+3000;
  rows[3].startedAt=rows[2].startedAt+15000;rows[3].endAt=rows[3].startedAt+3000;
  rows.at(-1).text='not-indexed';
  const src=path.join(dir,'rows.jsonl'),atlas=path.join(dir,'A #.html'),db=path.join(dir,'test.sqlite');
  const save=()=>{
    fs.writeFileSync(src,rows.map(r=>JSON.stringify(r)).join('\n'));
    call(['portable/atlas_html.py',src,atlas,'--force']);
    fs.appendFileSync(atlas,'<script>window.untrusted=1</script>');
  };
  const run=()=>call(['-m','portable.connections',db,atlas,dest,'--zone','Asia/Jerusalem']);
  save();
  call(['-c',[
    'import sys,json',
    'from memory.core import Atlas',
    'from memory.passages import put',
    'from contextlib import closing',
    'with closing(Atlas(sys.argv[1])) as g:',
    ' group=[]',
    ' for i,r in enumerate(json.load(sys.stdin)):',
    '  at=r["startedAt"];key=g.ingest(dict(id=r["id"],session=r["sessionId"],start_ms=at,end_ms=at+3000,wall_start_ms=at,text=r["text"]))',
    '  group.append(dict(uid=key,revision=g.source(key)["revision"]))',
    '  if i%2 and i<111:',
    '   v=([1,i*0.01] if i!=7 else [1,0.01])+[0]*30',
    '   put(g,model="demo-policy",sources=group,vector=v);group=[]'
  ].join('\n'),db],JSON.stringify(rows));
  rows[0].text+='out-of-date';save();
  assert.throws(run,e=>e.status===1&&!e.stderr.toString().includes('out-of-date'));
  rows[0].text=rows[0].text.replace('out-of-date','');save();run();
  assert.throws(run);
  assert.equal(fs.statSync(dest).mode&0o077,0);
  for(const part of ['window.untrusted','Unused metadata','not-indexed','invented','demo-policy'])
    assert.ok(!fs.readFileSync(dest,'utf8').includes(part));
}
async function probe(browser,width,height){
  const page=await browser.newPage({viewport:{width,height},timezoneId:'Pacific/Honolulu'});
  const errors=[];
  page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push('external')});
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(4500);
  const get=q=>page.locator(q);
  const fit=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  const act=k=>get('[data-do='+k+']').first().click();
  const url=pathToFileURL(dest).href;
  await page.goto(url+'#e-2');
  assert.equal(await get('.picked blockquote').textContent(),unsafe);
  assert.equal(await get('#seed .period bdi').first().textContent(),'13/05/2026');
  assert.equal(await get('article').count(),6);
  assert.equal(await get('article .actions a').first().getAttribute('href'),'A%20%23.html#e-7');
  assert.equal(await get('article .rank span bdi').first().textContent(),'1.00');
  await fit();
  await page.screenshot({path:'web-previews/connections-'+width+'.png'});
  await get('details').first().locator('summary').click();
  assert.equal(await get('details[open] blockquote').count(),2);
  await act('more');assert.equal(await get('article').count(),12);
  await act('follow');assert.ok(page.url().endsWith('#e-7'));
  await page.goBack();
  await get('#seed .picked').waitFor();
  assert.ok(page.url().endsWith('#e-2'));
  await get('#query').fill('الجسر');
  assert.ok(page.url().endsWith('#e-20'));
  assert.match(await get('#seed .picked blockquote').textContent(),/جِسْرِ/);
  await get('#query').fill('nothing has this wording');
  assert.equal(await get('[data-do=next]').isDisabled(),true);
  await get('#query').fill('#1');
  assert.ok(page.url().endsWith('#e-1'));
  await get('#query').fill('');
  await get('#gap').selectOption('3600000');
  await get('#day').selectOption('13/05/2026');
  assert.equal(await get('article').count(),0);
  await get('#day').selectOption('14/05/2026');
  assert.equal(await get('article').count(),6);
  await act('lang');await act('order');
  assert.equal(await get('html').getAttribute('dir'),'ltr');
  await act('next');
  assert.ok(page.url().endsWith('#e-3'));
  await get('#slider').press('End');
  assert.ok(page.url().endsWith('#e-109'));
  await fit();
  assert.equal(await page.evaluate(()=>!!(window.alarm||window.untrusted)),false);
  assert.deepEqual(errors,[]);
  await page.close();
}
(async()=>{
  try{
    fs.mkdirSync('web-previews',{recursive:true});
    build();
    const browser=await chromium.launch();
    try{for(const [w,h] of [[1280,860],[390,820],[320,680]])await probe(browser,w,h)}
    finally{await browser.close()}
    console.log('Verified related passages, two days, pointer safety, history, local clock, matching text and mobile layout.');
  }finally{fs.rmSync(dir,{recursive:true,force:true})}
})().catch(e=>{console.error(e);process.exitCode=1});
