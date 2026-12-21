'use strict';
// Run in Actions with node ci/ui/brief.cjs. All source material is invented here.
const {strict:assert}=require('node:assert');
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const {pathToFileURL}=require('node:url');
const out='web-previews',zone='Asia/Jerusalem';
const begin=Date.UTC(2026,5,18,5,0,0);
// An editorial exercise about an imaginary public coastal walk.
const first='לפני שמחליטים על המסלול, בואו נגיע לגשר בשמונה ונראה איפה יש צל.';
const unsafe='  </script><script>window.broken=1</script>\r\n& "רוח" <b>טקסט</b>  ';
const title='הליכת בוקר לבדיקת הצל לאורך הטיילת';
const base={topics:[['תכנון','תוואי הטיילת'],['שטח','צל ורוח']],kind:'action',title,
  body:'לצאת לסיור קצר באזור הגשר ולתעד את מקומות הצל בדרך אל המים. כדאי להשוות את המסלול המוצל לקיצור הדרך לאורך החוף.',
  project:'שביל הגאות',prior:[],priority:.76};
const source=(i,ms,extra={})=>({id:'ext-'+i,sessionId:'test-session',startedAt:ms,endAt:ms+12000,text:'דוגמה בלבד',topics:[['Excluded topic from source']],speaker:'S001',...extra});
const card=(i,o)=>({...base,number:i,cites:['ext-'+i],...o});
function fixture(){
  const rows=[
    source(0,begin-86400000,{text:'יש שביל שעולה אל הגשר מהצד הצפוני.'}),
    source(1,begin+17*60000,{text:first}),
    source(2,begin+47*60000,{text:'מה קורה למעגל התופים כשמתחילה רוח?',speaker:'S002'}),
    source(3,begin+3900000,{text:unsafe,originalText:'first hypothesis',verified:true,overlap:true}),
    source(4,begin+52*60000,{text:'The tide table is easier to read as a drawing.',speaker:'unknown'}),
    source(5,begin+53*60000,{text:'تغيّر مسار الرياح مع ارتفاع المدّ.',speaker:'S003'})
  ];
  const cards=[
    card(0,{kind:'observation',title:'שביל צפוני לגשר',body:'קיימת דרך נוספת שכדאי לבחון.'}),
    card(1,{cites:['ext-2','ext-1'],prior:[0]}),
    card(2,{kind:'question',title:'איפה אפשר לשמוע את גלי הים?',topics:[['קהילה','מוזיקה'],['שטח','צל ורוח']],
      body:'המיקום של מעגל התופים נשאר פתוח. ייתכן שכדאי לבחון שני אזורי התכנסות בשעות שונות.',project:'קולות החוף',prior:[1]}),
    card(3,{kind:'decision',title:'אימות נקודת המפגש',body:'האם מישהו אישר את המיקום?',topics:[['קהילה','מפגשים']],prior:[1]}),
    card(4,{kind:'idea',title:'A pocket-sized tide chart',body:'The tide table is easier to read',topics:[['תכנון','שילוט']],project:null}),
    card(5,{kind:'belief',title:'اتجاه الرياح عند الجسر',body:'احتمال تغيّر اتجاه الرياح في المساء.',topics:[['שטח','צל ורוח']],priority:.99})
  ];
  for(let i=6;i<84;i++){
    const time=begin+2*3600000+(i-6)*410000;
    rows.push(source(i,time,{text:'רשומת הדגמה '+i,sessionId:'test-session-b',speaker:'S004'}));
    cards.push(card(i,{title:'הערה מהסיור '+i,body:'הערה בדיונית לבדיקת הניווט בין חלקי הסקירה.',
      topics:i===83?[]:[['שטח','תיעוד','תחנה '+i%4]],kind:['vision','note','observation'][i%3],
      prior:[i-1],project:'מחברת השטח',priority:.35,privateVector:'no-private-fields'}));
  }
  cards.at(-1).cites=Array.from({length:13},(_,k)=>'ext-'+(83-k));
  for(let i=84;i<10000;i++)rows.push(source(i,begin+i*1000,{text:'excluded-source-marker '+i}));
  return {rows,cards};
}
const format=(p,...args)=>execFileSync('python3',['-B',p,...args],{stdio:'pipe'});
function build(dir){
  const atlas=path.join(dir,'Atlas.html'),src=path.join(dir,'export.jsonl'),input=path.join(dir,'cards.json'),dest=path.join(dir,'Brief.html');
  const {rows,cards}=fixture();
  fs.writeFileSync(src,rows.map(v=>JSON.stringify(v)).join('\n'));
  format('portable/atlas_html.py',src,atlas);
  fs.appendFileSync(atlas,'<script>window.fromSnapshot=1</script>\n');
  const run=(...extra)=>format('portable/brief.py',atlas,input,dest,'--zone',zone,...extra);
  fs.writeFileSync(input,JSON.stringify(cards));
  const start=Date.now();run();
  console.log(JSON.stringify({briefRows:rows.length,proposedCards:cards.length,buildMs:Date.now()-start,bytes:fs.statSync(dest).size}));
  assert.throws(()=>run(),/output exists/);
  assert.equal(fs.statSync(dest).mode&0o077,0);
  const original=fs.readFileSync(dest);
  for(const excluded of ['excluded-source-marker','Excluded topic from source','no-private-fields','test-session','window.fromSnapshot','ext-3']){
    assert.equal(original.includes(excluded),false,'nonessential source content omitted');
  }
  for(const invalid of [
    [card(2,{cites:['private-not-found']})],[card(2,{prior:[1]})],[card(2,{prior:[2]})],
    [card(1),card(1)],[card(2,{kind:'fact'})],[card(1,{priority:2})],[card(1,{cites:[]})]
  ]){
    fs.writeFileSync(input,JSON.stringify(invalid));
    assert.throws(()=>run('--force'),err=>err.status===1&&!err.stderr.toString().includes('private-not-found'));
  }
  fs.writeFileSync(input,JSON.stringify(cards));
  fs.appendFileSync(src,'\n'+JSON.stringify(rows[1]));
  format('portable/atlas_html.py',src,atlas,'--force');
  assert.throws(()=>run('--force'),/ambiguous citation ID/);
  assert.deepEqual(fs.readFileSync(dest),original);
  fs.writeFileSync(src,rows.map(v=>JSON.stringify(v)).join('\n'));
  format('portable/atlas_html.py',src,atlas,'--force');
  // Includes only the corresponding anchors even when IDs and row numbers differ.
  return pathToFileURL(dest).href;
}
async function testPage(browser,url,width,height,runAll){
  const ctx=await browser.newContext({viewport:{width,height},timezoneId:'Pacific/Honolulu',reducedMotion:'reduce'});
  const page=await ctx.newPage(),errors=[];
  ctx.on('request',r=>{if(!r.url().startsWith('file:'))errors.push('unexpected request')});
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(7000);
  const get=q=>page.locator(q);
  const geometry=async()=>{
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no horizontal overflow at '+width);
    assert.equal(await page.locator('#bars .bar').count(),24);
  };
  const shot=name=>page.screenshot({path:path.join(out,'brief-'+name+'.png')});
  await page.goto(url);
  await page.waitForSelector('article');
  const focused=async selector=>assert.ok(await page.evaluate(s=>document.activeElement.matches(s),selector),'focus on '+selector);
  const keyboard=async()=>{
    await get('.skip').press('Enter');await focused('#heading h2');
    const enabled=get('.bar:enabled');
    assert.equal(await get('.bar[tabindex="0"]').count(),1);
    await get('.bar[tabindex="0"]').press('End');
    assert.ok(await enabled.last().evaluate(e=>e===document.activeElement));
    await page.keyboard.press('Home');
    assert.ok(await enabled.first().evaluate(e=>e===document.activeElement));
    await page.keyboard.press('Enter');
    await focused('.bar[aria-pressed="true"]');
    await page.keyboard.press('Enter');
    await focused('.bar[aria-pressed="false"]');
    await get('#b-1 .proof-toggle').press('Enter');
    await focused('#b-1 [aria-expanded="true"]');
    assert.equal(await get('#b-1').getAttribute('aria-describedby'),'origin-1');
    assert.match(await get('#b-1 .cite').first().getAttribute('aria-label'),/#e-2.*(New tab|בלשונית חדשה)/);
    await page.keyboard.press('Enter');
    await focused('#b-1 [aria-expanded="false"]');
    await page.evaluate(()=>scrollTo(0,0));
  };
  assert.equal(await get('html').getAttribute('dir'),'rtl');
  if(width===390)await keyboard();
  assert.equal(await get('#day').inputValue(),'2026-06-18');
  assert.equal(await get('.note').count(),16);
  assert.equal(await get('article h3').first().textContent(),title);
  assert.equal(await get('#b-1 .origin').textContent(),'פרשנות AI לבדיקה');
  assert.match(await get('#b-1 time').textContent(),/08:17.*08:47/);
  assert.match(await get('#colophon').textContent(),/10000/);
  await geometry();
  if(width===1440||width===390)await shot(width+'-he');
  await get('#b-1 .proof-toggle').click();
  assert.equal(await get('#b-1 blockquote').first().textContent(),first);
  assert.equal(await get('#b-1 .cite').first().getAttribute('href'),'Atlas.html#e-2');
  await geometry();
  if(width===390){
    await get('#b-1').evaluate(el=>el.scrollIntoView());
    await shot('390-evidence');
    await get('#b-1 .proof-toggle').click();
    await get('.outline-toggle').click();
    await get('.branch').filter({hasText:'שטח'}).click();
    assert.match(await get('.outline-toggle').textContent(),/שטח/);
    await get('.reset').click();
    await page.evaluate(()=>scrollTo(0,0));
  }
  await get('.lang').press('Enter');
  await focused('.lang');
  assert.equal(await get('html').getAttribute('dir'),'ltr');
  if(width===390)await keyboard();
  await geometry();
  if(width===1440||width===390)await shot(width+'-en');
  if(runAll){
    const newTab=ctx.waitForEvent('page');
    await get('#b-1 .cite').first().click();
    const snapshot=await newTab;
    await snapshot.waitForSelector('#e-2');
    assert.equal(await snapshot.locator('#e-2 blockquote').textContent(),first);
    await snapshot.close();
    await get('#b-1 .refs-toggle').click();
    assert.match(await get('#b-1 .links').textContent(),/Builds on/);
    assert.match(await get('#b-1 .links').textContent(),/Continued in/);
    assert.match(await get('#b-1 .links').textContent(),/Shared topic only/);
    await get('#b-1 [data-act="jump"][data-v="0"]').click();
    assert.equal(await get('#day').inputValue(),'2026-06-17');
    assert.equal(await get('.target').getAttribute('id'),'b-0');
    await get('#b-0 .back').click();
    assert.equal(await get('#day').inputValue(),'2026-06-18');
    assert.equal(await get('#b-1 blockquote').first().textContent(),first);
    await get('#b-3 .proof-toggle').click();
    assert.equal(await get('#b-3 blockquote').first().textContent(),unsafe);
    assert.match(await get('#b-3 .proof').textContent(),/Reviewed transcript/);
    assert.match(await get('#b-3 .byline').textContent(),/Overlap/);
    assert.equal(await page.evaluate(()=>window.broken),undefined);
    assert.equal(await page.evaluate(()=>window.fromSnapshot),undefined);
    await get('#order').selectOption('priority');
    assert.equal(await get('article').first().getAttribute('id'),'b-5');
    await get('#kind').selectOption('belief');
    assert.equal(await get('article').count(),1);
    await get('.reset').click();
    await get('.bar[data-v="8"]').click();
    assert.equal(await get('article').count(),4);
    await get('.clearhour').click();
    await get('.branch').filter({hasText:'שטח'}).click();
    await get('.branch').filter({hasText:'תיעוד'}).click();
    await get('.branch').filter({hasText:'תחנה 2'}).click();
    assert.equal(await get('.crumb').count(),3);
    assert.equal(await get('article').first().getAttribute('id'),'b-6');
    await get('.reset').click();
    await get('#project').selectOption('-');
    assert.equal(await get('article').count(),1);
    assert.equal(await get('article').first().getAttribute('id'),'b-4');
    assert.equal(await get('#b-4 blockquote').textContent(),'The tide table is easier to read');
    assert.equal(await get('#b-4 p.body').count(),0);
    assert.match(await get('#b-4 figure strong').textContent(),/תמלול המשוער|unverified transcript/);
    await get('.reset').click();
    await get('#search').fill('تغير مسار');
    await page.waitForFunction(()=>document.querySelectorAll('.note').length===1);
    assert.equal(await get('article').first().getAttribute('id'),'b-5');
    await get('#search').fill('no results marker');
    await get('.empty').waitFor();
    await get('.empty button').click();
    await get('#day').selectOption('*');
    await get('[data-act="page"]').last().click();
    assert.equal(await get('article').first().getAttribute('id'),'b-16');
    await page.goto(url+'#b-83');
    await get('#b-83 .proof-toggle').click();
    assert.equal(await get('#b-83 figure').count(),6);
    await get('#b-83 [data-act="sourcePage"]').last().click();
    await get('#b-83 [data-act="sourcePage"]').last().click();
    assert.equal(await get('#b-83 figure').count(),1);
    assert.equal(await page.evaluate(()=>window.localStorage.length),0);
    await geometry();
  }
  assert.deepEqual(errors,[]);
  await ctx.close();
}
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const dir=fs.mkdtempSync(path.join(process.env.RUNNER_TEMP||os.tmpdir(),'atlas-brief-'));
  const browser=await chromium.launch();
  try{
    const url=build(dir);
    for(const [w,h] of [[390,844],[320,780],[768,940],[1440,1040]])await testPage(browser,url,w,h,w===1440);
    console.log('Daily brief checks passed for source fidelity, time zones, cross-references, filters, RTL and LTR.');
  }finally{
    await browser.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
