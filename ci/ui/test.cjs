// Exercise bundled assets, with and without a simulated Android bridge.
// No microphone, audio, personal data, public network or cloud account used.
const { chromium }=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const { pathToFileURL }=require('node:url');

const home=pathToFileURL(path.resolve('web/index.html')).href;
const dir='web-previews';
const problems=[];
const date18=()=>new Date(2026,5,18,9,4,0).getTime();
const act=(page,key)=>page.locator('[data-act="'+key+'"]').first();
const click=(page,key)=>act(page,key).click();
const nav=(page,key)=>page.locator('nav [data-act="'+key+'"]').click();
const dialogClick=(page,key)=>page.locator('dialog '+(key==='close'?'.dialog-head ':'')+'[data-act="'+key+'"]').click();
const assertText=async(page,selector,regex)=>assert.match((await page.locator(selector).first().textContent())||'',regex);

async function pageFor(browser,width,height=890,bridge=false) {
  const page=await browser.newPage({viewport:{width,height},timezoneId:'Asia/Jerusalem',reducedMotion:'reduce'});
  page.setDefaultTimeout(6000);
  page.on('pageerror',e=>problems.push(e.message));
  page.on('console',m=>{ if(m.type()==='error')problems.push(m.text()) });
  page.on('request',r=>{if(!r.url().startsWith('file:'))problems.push('Unexpected request to '+r.url())});
  page.on('requestfailed',r=>problems.push('Failed to load '+r.url()));
  if(bridge)await page.addInitScript(fakeNative);
  await page.goto(home);
  await page.waitForSelector('#dial');
  return page;
}
async function checkGeometry(page,name){
  const metrics=await page.evaluate(()=>{
    const box=selector=>document.querySelector(selector).getBoundingClientRect();
    const headerHeight=box('header').height;
    const nav=box('nav');
    const overlap=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*
      Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
    const colliding=[...document.querySelectorAll('header button')].filter(b=>overlap(nav,b.getBoundingClientRect())>1).map(el=>el.textContent);
    const onScreen=[...document.querySelectorAll('header button, nav button, #dial, .steps, .date, .scales')].every(el=>{
      const b=el.getBoundingClientRect();
      return b.left>=-1&&b.right<=window.innerWidth+1;
    });
    return {
      width:innerWidth,content:document.documentElement.scrollWidth,colliding,
      timeTargets:[...document.querySelectorAll('.steps button,.scales .scale')].filter(el=>{
        const b=el.getBoundingClientRect();
        return b.width<44||b.height<44||el.scrollWidth>el.clientWidth+1||
          (innerWidth<=420&&innerHeight>=672&&overlap(nav,b)>1);
      }).map(el=>el.getAttribute('aria-label')||el.textContent),
      onScreen,headerHeight,dialWidth:box('#dial').width,
      activeNav:document.querySelector('nav .active')?.textContent,
      heading:document.querySelector('.date')?.textContent
    };
  });
  console.log(name,JSON.stringify(metrics));
  assert.ok(metrics.content<=metrics.width+1,name+' horizontal overflow');
  assert.ok(metrics.onScreen,name+' offscreen controls');
  assert.equal(metrics.colliding.length,0,name+' nav overlaps '+metrics.colliding.join('/'));
  assert.ok(metrics.dialWidth>=142,name+' undersized dial');
  if(metrics.width<=760)assert.deepEqual(metrics.timeTargets,[],name+' time controls should fit 44px touch targets');
  await page.screenshot({path:path.join(dir,name+'.png'),animations:'disabled'});
}
async function responsive(browser){
  const page=await pageFor(browser,390,844);
  for (const [width,height] of [[320,672],[390,844],[760,1024],[768,1024],[1051,840],[1440,960]]){
    await page.setViewportSize({width,height});
    await checkGeometry(page,'he-'+width);
    await click(page,'language');
    assert.equal(await page.locator('html').getAttribute('dir'),'ltr');
    await checkGeometry(page,'en-'+width);
    await click(page,'language');
  }
  await page.close();
}

async function demo(browser){
  const page=await pageFor(browser,390,844);
  const boundaries=await page.evaluate(()=>{
    const cursor=new AtlasReplay({from:10,to:100,times:[0,10,10,19,50,50,99,100]});
    const forward=[cursor.at],backward=[];
    while(cursor.step(true))forward.push(cursor.at);
    while(cursor.step(false))backward.push(cursor.at);
    const large=new AtlasReplay({from:0,to:50000,times:Array.from({length:50000},(_,i)=>i),overview:true});
    let steps=0;
    while(large.step(true,true)&&steps<100)steps++;
    return {forward,backward,steps,last:large.at};
  });
  assert.deepEqual(boundaries.forward,[10,19,50,99]);
  assert.deepEqual(boundaries.backward,[50,19,10]);
  assert.ok(boundaries.steps<=90&&boundaries.last===49999);
  assert.equal(await page.locator('html').getAttribute('dir'),'rtl');
  assert.equal(await page.locator('.total').textContent(),'20');
  await assertText(page,'.source-label',/בדיונית/);
  const source=await page.locator('blockquote').first().textContent();
  await click(page,'language');
  assert.equal(await page.locator('blockquote').first().textContent(),source);
  await assertText(page,'.source-label',/Fictional/);
  await assertText(page,'.synthesis',/Derived summary/);
  await click(page,'replay');
  const dialTime=async()=>page.locator('#replay-range').inputValue();
  assert.equal(await page.locator('.total').textContent(),'1');
  assert.equal(await page.locator('#preview-text').textContent(),source);
  const first=await dialTime();
  await page.keyboard.press('ArrowRight');
  assert.equal(await page.locator('.total').textContent(),'2');
  assert.notEqual(await dialTime(),first);
  const kept=await dialTime();
  await click(page,'preview');
  await dialogClick(page,'focusMinute');
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'0');
  assert.equal(await page.locator('.source-target').count(),1);
  await click(page,'returnReplay');
  assert.equal(await dialTime(),kept);
  await click(page,'zoomIn');
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'1');
  await page.keyboard.press('=');
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'0');
  await page.keyboard.press('-');await page.keyboard.press('-');
  assert.equal(await dialTime(),kept);
  await page.keyboard.press('End');
  assert.equal(await page.locator('.total').textContent(),'20');
  await click(page,'previousEvent');
  assert.equal(await page.locator('.total').textContent(),'19');
  await click(page,'playReplay');
  await page.waitForFunction(()=>document.querySelector('.total')?.textContent==='20');
  await page.screenshot({path:path.join(dir,'replay-en.png')});
  assert.equal(await page.locator('.appearing').first().evaluateAll(nodes=>nodes.every(el=>getComputedStyle(el).animationName==='none')),true);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('#replay').count(),0);
  await click(page,'today');
  await page.locator('.relation .orb').first().click();
  assert.equal(await page.locator('.total').textContent(),'3','co-occurrence count equals shared evidence');
  await assertText(page,'.crumbs',/Studio/);
  await click(page,'rootTopic');
  await click(page,'sort');
  assert.notEqual(await page.locator('blockquote').first().textContent(),source);
  await click(page,'sort');
  assert.equal(await page.locator('blockquote').first().textContent(),source);
  const rail=page.locator('#bars');
  await rail.locator('[tabindex="0"]').focus();
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'1');
  await click(page,'today');
  await rail.evaluate(el=>el.scrollIntoView({block:'center'}));
  const track=await rail.boundingBox();
  await page.mouse.move(track.x+track.width*.2,track.y+16);
  await page.mouse.down();
  await page.mouse.move(track.x+track.width*.38,track.y+16,{steps:5});
  assert.ok(await page.locator('.scrub').isVisible());
  await page.mouse.up();
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'1');
  await click(page,'today');
  const anchor=await act(page,'calendar').textContent();
  await click(page,'prev');
  assert.notEqual(await act(page,'calendar').textContent(),anchor);
  await click(page,'next');
  assert.equal(await act(page,'calendar').textContent(),anchor);
  await click(page,'cumulative');
  assert.ok(Number(await page.locator('.total').textContent())>20);
  await click(page,'cumulative');
  const box=await page.locator('#dial').boundingBox();
  const cx=box.x+box.width/2,cy=box.y+box.height/2,r=box.width*.40;
  await page.mouse.move(cx,cy-r);
  await page.mouse.down();
  for(let i=1;i<=12;i++){
    const a=i*Math.PI/24;await page.mouse.move(cx+r*Math.sin(a),cy-r*Math.cos(a));
  }
  await page.mouse.up();
  assert.notEqual(await act(page,'calendar').textContent(),anchor,'dial drag changed day');
  await click(page,'today');
  await page.locator('#dial').focus();
  await page.keyboard.press('ArrowRight');
  assert.notEqual(await act(page,'calendar').textContent(),anchor,'dial keys changed day');
  await click(page,'today');
  for (let i of [5,4,3,2,1,0]){
    await page.locator('[data-act="scale"][data-value="'+i+'"]').click();
    assert.equal(await page.locator('.scale.active').getAttribute('data-value'),String(i));
    const range=await page.locator('#dial').evaluate(el=>['min','now','max'].map(k=>Number(el.getAttribute('aria-value'+k))));
    assert.deepEqual(range,[[0,4,59],[0,9,23],[1,18,30],[1,25,53],[1,6,12],[2020,2026,2029]][i]);
  }
  assert.equal(await page.locator('.total').textContent(),'2');
  await assertText(page,'.meta',/Overlap/);
  await click(page,'today');
  await page.locator('.node[aria-label^="Studio"]').click();
  assert.ok(Number(await page.locator('.total').textContent())<20);
  await assertText(page,'.crumbs',/Studio/);
  await click(page,'tree');
  await assertText(page,'.tree',/Concept/);
  await page.locator('.tree-link').filter({hasText:'Concept'}).first().click();
  await assertText(page,'.crumbs',/Concept/);
  await click(page,'rootTopic');
  await click(page,'tree');
  await click(page,'calendar');
  await page.fill('#date','2026-06-17');
  await page.locator('#picker button').click();
  await assertText(page,'.date',/17/);
  await click(page,'today');
  await nav(page,'transcript');
  await click(page,'daily');
  await assertText(page,'.daily-panel',/Review the day/);
  await assertText(page,'.daily-stat.pending bdi',/^17$/);
  await assertText(page,'.daily-stat.accepted bdi',/^2$/);
  await page.locator('.daily-stat.accepted').click();
  assert.equal(await page.locator('.excerpt').count(),2);
  await page.locator('[data-act="kind"][data-value="decision"]').click();
  assert.equal(await page.locator('.excerpt').count(),1);
  await click(page,'dayProject');
  await page.fill('#day-project','Tide map');
  await page.locator('#day-project-form .primary').click();
  assert.equal(await page.locator('.excerpt').count(),1);
  await page.screenshot({path:path.join(dir,'day-review.png')});
  await click(page,'today');
  await nav(page,'transcript');
  await click(page,'search');
  await page.fill('#search-input','gold');
  await page.locator('#search button').click();
  assert.equal(await page.locator('.excerpt').count(),1);
  await assertText(page,'blockquote',/gold/);
  await click(page,'review');
  const original=await page.locator('#review-text').inputValue();
  await page.fill('#review-text','A corrected hypothetical line.');
  assert.equal(await page.locator('#verified').isChecked(),false);
  await page.fill('#review-speaker','A');
  await page.fill('#review-project','Project example');
  await page.selectOption('#review-decision','accepted');
  await page.locator('#review button.primary').click();
  await assertText(page,'.modal-status',/Recheck/);
  await page.fill('#review-topics','One / Two / Three / Four / Five / Six / Seven');
  await page.locator('#review button.primary').click();
  await assertText(page,'.modal-status',/levels/);
  await page.fill('#review-topics','Project example / Design\nAnother topic');
  await page.selectOption('#review-kind','vision');
  await page.locator('#review-relevance').press('End');
  assert.equal(await page.locator('#review-decision').inputValue(),'pending');
  await page.selectOption('#review-decision','accepted');
  await page.locator('#review button.primary').click();
  await click(page,'clearSearch');
  await click(page,'search');await page.fill('#search-input','hypothetical');
  await page.locator('#search button').click();
  await assertText(page,'.source-label',/Edited version/);
  await assertText(page,'.synthesis',/Vision.*100%/);
  await assertText(page,'.tags',/Project example \/ Design/);
  await assertText(page,'.revision-tools',/Accepted/);
  assert.equal(await page.locator('.compare blockquote').textContent(),original);
  await click(page,'history');
  assert.equal(await page.locator('.revision').count(),2);
  assert.equal(await page.locator('.revision blockquote').first().textContent(),original);
  await page.screenshot({path:path.join(dir,'transcript-revisions.png')});
  await dialogClick(page,'close');
  await click(page,'inspect');
  await assertText(page,'dialog',/sample-/);
  await assertText(page,'.no-words',/No word-level timing/);
  await dialogClick(page,'focusMinute');
  assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'0');
  await click(page,'today');
  await page.locator('[data-act="kind"][data-value="action"]').click();
  await assertText(page,'.synthesis',/Proposed action/);
  await click(page,'filters');
  await page.selectOption('#relevance','0.9');
  await page.locator('#filter button.primary').click();
  assert.ok(await page.locator('.filter-button.active').isVisible());
  await page.screenshot({path:path.join(dir,'transcript-filter.png')});
  await nav(page,'record');await assertText(page,'dialog',/never uses your microphone/);
  await dialogClick(page,'close');
  await nav(page,'library');
  const chooser=page.waitForEvent('filechooser');await click(page,'import');
  const text='<img src=x onerror=alert("x")>\n  Exact   text.  ';
  const row={id:'fixture',sessionId:'fake-session',startedAt:date18(),text,verified:false,
    summary:'A proposal',speaker:'S001',kind:'action',topics:[['Imported','Detail']],overlap:true};
  await (await chooser).setFiles({name:'demo.jsonl',mimeType:'application/jsonl',buffer:Buffer.from(JSON.stringify(row)+'\n')});
  await page.waitForSelector('.source.file');
  assert.equal(await page.locator('blockquote').first().textContent(),text,'verbatim line preserved including whitespace');
  assert.equal(await page.locator('img').count(),0,'HTML escaped literally');
  await assertText(page,'.source-label',/unverified/);
  assert.equal(await page.locator('[data-act="review"]').count(),0,'file mode is read-only');
  await assertText(page,'.synthesis',/Proposed action/);
  await click(page,'source');await dialogClick(page,'forget');
  assert.equal(await page.locator('.total').textContent(),'20');
  await page.close();
}

async function keyboardUI(browser){
  const page=await pageFor(browser,390,844);
  const focus=async selector=>assert.ok(await page.evaluate(s=>document.activeElement.matches(s),selector),'focus on '+selector);
  const press=key=>page.keyboard.press(key);
  const enter=selector=>page.locator(selector).first().press('Enter');
  await press('Tab');await focus('.skip[href="#nav"]');
  await press('Enter');await focus('#nav .active');
  for(const lang of ['he','en']){
    assert.equal(await page.locator('html').getAttribute('lang'),lang);
    const units=page.getByRole('group',{name:lang==='he'?'יחידת זמן':'Time scale'});
    assert.equal(await units.getByRole('button').count(),6);
    assert.equal(await act(page,'prev').getAttribute('aria-label'),lang==='he'?'היום הקודם':'Previous day');
    await enter('.skip[href="#dial"]');await focus('#dial');
    await press('Home');await assertText(page,'.dial-value',/^01$/);
    assert.equal(await page.locator('#dial').getAttribute('aria-valuenow'),'1');
    await press('End');await assertText(page,'.dial-value',/^30$/);
    assert.equal(await page.locator('#dial').getAttribute('aria-valuenow'),'30');
    await press('-');await focus('#dial');
    assert.equal(await page.locator('.scale.active').getAttribute('data-value'),'3');
    assert.equal(await act(page,'next').getAttribute('aria-label'),lang==='he'?'השבוע הבא':'Next week');
    await enter('[data-act=today]');await focus('[data-act=today]');
    assert.equal(await page.locator('.node[tabindex="0"]').count(),1);
    await page.locator('.hub').focus();
    await press('ArrowRight');await focus('.root-node');
    await press('End');await focus('.satellite');
    await press('Home');await focus('.hub');
    await press('ArrowRight');await press('Enter');await focus('.crumbs .last');
    await enter('[data-act=rootTopic]');
    // A fold only changes disclosure. Branch selection changes the map.
    // Exercise the accessible button names and navigation in both directions.
    await enter('.chart-tools [data-act=tree]');
    const en=lang==='en',forward=en?'ArrowRight':'ArrowLeft',back=en?'ArrowLeft':'ArrowRight';
    const tree=page.getByRole('list',{name:en?'Topic hierarchy':'היררכיית נושאים',exact:true});
    const fold=tree.getByRole('button',{name:en?'Subtopics of Studio':'תתי־נושאים של סטודיו'});
    const primary=tree.getByRole('button',{name:en?/^Studio ·/:/^סטודיו ·/});
    const child=en?'Concept':'קונספט';
    const snapshot=()=>tree.ariaSnapshot();
    assert.ok((await snapshot()).includes(child));
    await fold.press('Space');
    assert.equal(await fold.getAttribute('aria-expanded'),'false');
    assert.ok(!(await snapshot()).includes(child),'collapsed branches leave the accessibility tree');
    await press('Tab');
    assert.ok(await primary.evaluate(b=>b===document.activeElement));
    await press(forward);
    assert.equal(await fold.getAttribute('aria-expanded'),'true');
    assert.ok((await snapshot()).includes(child));
    await press(forward);await focus('.tree ul .tree-link');
    await press('ArrowDown');await focus('.tree ul .tree-link');
    await press('ArrowUp');await press(back);
    assert.ok(await primary.evaluate(b=>b===document.activeElement));
    await page.evaluate(()=>scrollTo(0,0));
    await page.screenshot({path:dir+'/topic-tree-'+lang+'.png'});
    await tree.getByRole('button',{name:new RegExp('^'+child+' ·')}).press('Enter');
    await focus('.crumbs .last');
    const path=page.getByRole('group',{name:en?'Topic path':'נתיב הנושא'});
    assert.equal(await path.locator('[aria-current=location]').textContent(),child);
    assert.match(await snapshot(),en?/Sounds/:/צלילים/);
    await enter('.crumbs [data-act=rootTopic]');
    await enter('.chart-tools [data-act=tree]');
    await enter('.skip[href="#readings"]');await focus('#readings h2');
    const source=page.locator('.excerpt').first();
    await assertText(page,'.excerpt .source-label',lang==='he'?/בדיונית/:/Fictional/);
    assert.equal(await source.getByRole('group',{name:lang==='he'?'נוסח התמליל':'Transcript wording'}).count(),1);
    assert.equal(await source.getByRole('group',{name:lang==='he'?'פרשנות וסיווג':'Interpretation and category'}).count(),1);
    await enter('.excerpt [data-act=inspect]');await press('Escape');
    await page.waitForSelector('dialog',{state:'hidden'});await focus('[data-act=inspect]');
    await enter('[data-act=replay]');await focus('#replay-range');
    await press('ArrowRight');
    await page.evaluate(()=>scrollTo(0,0));
    await page.screenshot({path:dir+'/keys-mobile-'+lang+'.png'});
    for(const width of [390,320,760]){
      await page.setViewportSize({width,height:844});
      const clips=await page.evaluate(()=>['#preview-origin','#summary-state','#replay-help'].filter(s=>{
        const node=document.querySelector(s);
        return node.scrollWidth>node.clientWidth+1||node.scrollHeight>node.clientHeight+1;
      }));
      assert.deepEqual(clips,[],'readable source and proposal labels at '+width+' '+lang);
    }
    await page.setViewportSize({width:390,height:844});
    const open=page.getByRole('button',{name:lang==='he'?/פרטי מקור ותמלול/:/Inspect source transcript/});
    await open.press('Enter');
    await page.waitForSelector('dialog blockquote');await press('Escape');
    await page.waitForSelector('dialog',{state:'hidden'});await focus('[data-act=preview]');
    await press('Escape');await page.waitForSelector('#dial');
    if(lang==='he'){await enter('#header .language');await focus('#header .language')}
  }
  await page.close();
  console.log('Hebrew and English keyboard checks passed for skip links, graph, time controls, source and proposal reading order.');
}

function fakeNative(){
  const now=new Date();now.setHours(9,0,0,0);
  const id='native-test',start=+now;
  const rows=Array.from({length:208},(_,i)=>({
    id:'r'+i,sessionId:id,startedAt:start+i*1000,endAt:start+i*1000+700,offsetMs:i*900,
    kind:'action',speaker:'S001',text:i===207?'':'Example '+i,verified:false,
    model:'test-model',topics:[['Local','Review']],overlap:i===207,
    words:i===108?[{text:'Example',start_ms:i*900,end_ms:i*900+300,probability:.94,speaker:'S001',attribution:'assigned'},
      {text:' '+i,start_ms:i*900+300,end_ms:i*900+700,probability:.72,speaker:'unknown',
       attribution:'unconfirmed',overlap_ms:82,candidates:['S001','S002'],review:true,cross_check:'disagree',
       primary_speaker:'S001',secondary_speaker:'S002',primary_attribution:'assigned',secondary_attribution:'assigned'}]:[]
  })).reverse();
  let recordings=[{id,startedAt:start,durationMs:210000,endedAt:start+211000,segments:9,bytes:400000,status:'interrupted',recovered:true,stopReason:'process_loss',signalWarnings:2,routeChanges:1}];
  let state={status:'idle',retentionDays:0,segmentSeconds:30,bitrateKbps:48,savedMs:0,freeBytes:1e9,level:.4};
  window.quietAvailable=()=>{state.quietCuts=false;window.atlasEvent({type:'changed'})};
  let engine={state:'absent',pending:0};
  window.hebrewPack=(status,enabled=false,base=engine.state)=>{
    Object.assign(engine,{state:base,hebrewState:status,hebrewEnabled:enabled});
    Object.assign(rows.find(r=>r.id==='r108'),{timing:'zipformer-emission-estimate-v1',model:'zipformer2-he-66m-int8/fixture',language:'he'});
    window.atlasEvent({type:'engine'});
  };
  window.reviewPack=(status,fallback=false,base=engine.state)=>{
    Object.assign(engine,{state:base,reviewAvailable:true,reviewState:status,reviewFallback:fallback});
    if(fallback)rows.find(r=>r.id==='r108').reviewFallback=true;
    if(status==='ready')rows.find(r=>r.id==='r109').acousticReview=true;
    window.atlasEvent({type:'engine'});
  };
  let backup={state:'off'};
  let restore={state:'idle'};
  window.restoreTransition=(fields,emit=true)=>{
    restore={...restore,...fields};
    if(!emit)return;
    window.atlasEvent({type:'restore',...restore});
    if(restore.state==='completed'){
      recordings.unshift({id:restore.id,origin:'timeline',sourceType:restore.sourceType,importedAt:Date.UTC(2026,10,20,10),
        sourceSessionId:restore.sourceType==='folder'?(restore.hasEndReceipt?'folder-with-end':'folder-source'):'earlier-source',
        hasEndReceipt:restore.hasEndReceipt,
        startedAt:restore.startedAt,endedAt:restore.endedAt,durationMs:restore.durationMs,
        retentionDays:restore.retentionDays,segments:restore.totalSegments,bytes:restore.totalBytes,status:'completed'});
      window.atlasEvent({type:'changed'});
    }
  };
  const namedRows=Array.from({length:57},(_,i)=>({
    id:id+'@'+i*1000,sessionId:id,speaker:i===4?'custom label':'S001',revision:i===4?1:0,
    startedAt:start+i*1000,endAt:start+i*1000+800,offsetMs:i*1000,
    text:i===5?'First 800 characters…':'Synthetic '+i,truncated:i===5,
    eligible:i===0||i>4,reason:[undefined,'overlap','uncertain','conflict','reviewed'][i]
  }));
  const versions=new Map();
  const notify=()=>setTimeout(()=>window.atlasEvent({type:'changed'}),25);
  window.calls=[];
  window.useTieFixture=entries=>{
    rows.splice(0,rows.length,...entries.reverse());
    window.atlasEvent({type:'evidence',sessionId:id});
  };
  window.largeReplayFixture=(n=1300)=>{
    const previous=new Date(start);previous.setDate(previous.getDate()-1);
    const synthetic=Array.from({length:n+24},(_,p)=>{
      const i=p-24,stamp=(i<0?+previous:start)+(i===512?511:i)*1000;
      return {id:'large-'+p,sessionId:id,startedAt:stamp,endAt:stamp+750,offsetMs:p*1000,
        speaker:i%2===0?'S001':'S002',kind:'action',relevance:i%4<2 ? .95 : .4,
        text:'Synthetic '+i,summary:'Derived '+i,project:'Atlas',verified:false,
        topics:[['Studio','Draft'],...(i>=0&&i<180?[['Garden','Care']]:[]),...(i%5?[]:[['Studio','Revision']])]};
    });
    rows.splice(0,rows.length,...synthetic.reverse());
    window.atlasEvent({type:'evidence',sessionId:id});
  };
  window.denseMinuteFixture=()=>{
    for(const row of rows){
      const i=Number(row.text.split(' ')[1]);
      if(i<1040)continue;
      // At the second-to-last transcript page boundary, two rows share
      // one wall timestamp. Only their media positions distinguish them.
      row.startedAt=start+21*60000+((i===1200?1199:i)-1040)*180;
      row.endAt=row.startedAt+160;
    }
    window.atlasEvent({type:'evidence',sessionId:id});
  };
  window.AtlasNative={call(raw){
    const r=JSON.parse(raw),res={ok:true};
    if(r.action!=='state')window.calls.push(r);
    switch(r.action){
      case 'state':return JSON.stringify({...res,...state});
      case 'list':res.sessions=recordings;break;
      case 'restoreStatus':Object.assign(res,restore,{folderSupported:window.withFolders===true});break;
      case 'restoreTimeline':case 'restoreFolder':
        if(!r.consent||restore.state!=='idle')return JSON.stringify({ok:false,errorCode:'consent'});
        if(window.refuseRestore)return JSON.stringify({ok:false,errorCode:'recording',error:'Sensitive diagnostic'});
        restore={state:'choosing',sourceType:r.action==='restoreFolder'?'folder':'zip'};break;
      case 'confirmRestore':
        if(!r.consent||restore.state!=='preview'||restore.previewId!==r.previewId||
          (restore.sourceType==='folder'&&restore.hasEndReceipt!==true&&r.acceptPartial!==true)||
          restore.freeBytes<restore.requiredBytes||![0,1,7,30,90].includes(r.retentionDays))
          return JSON.stringify({ok:false,errorCode:'changed'});
        restore={...restore,state:'restoring',retentionDays:r.retentionDays};break;
      case 'cancelRestore':restore={state:'cancelling'};break;
      case 'dismissRestore':restore={state:'idle'};break;
      case 'query':case 'rollup':case 'replayIndex':{
        const hits=rows.filter(i=>i.startedAt>=r.from&&i.startedAt<r.to&&(!r.q||i.text.includes(r.q))&&
          (!r.sessionId||r.sessionId===i.sessionId)&&(!r.project||r.project===i.project)&&
          (!r.speaker||r.speaker===(i.speaker||'unknown'))&&(!r.minRelevance||i.relevance>=r.minRelevance)&&
          (!r.related||i.topics.some(path=>r.related.every((label,z)=>label===path[z])))&&
          (!r.topic||i.topics.some(path=>r.topic.every((label,z)=>label===path[z]))));
        const subset=hits.filter(i=>(!r.kind||r.kind===i.kind)&&(!r.decision||(i.decision||'pending')===r.decision));
        if(r.action==='replayIndex'){
          subset.reverse();
          const key=i=>[i.startedAt,i.sessionId,i.offsetMs];
          const prev=r.after?subset.findIndex(i=>key(i).every((x,j)=>x===r.after[j])):-1;
          if(r.after&&prev<0)throw Error('Invalid cursor');
          const offset=prev>=0&&window.repeatBoundary?prev:prev+1;
          const part=subset.slice(offset,offset+Math.min(512,r.limit));
          const dict=new Map();res.paths=[];res.rows=[];res.keys=[];
          for(const row of part){
            res.rows.push([row.startedAt,...row.topics.map(path=>{
              const code=JSON.stringify(path);
              if(!dict.has(code)){dict.set(code,res.paths.length);res.paths.push(path)}
              return dict.get(code);
            })]);
            res.keys.push([row.sessionId,row.offsetMs]);
          }
          res.more=offset+part.length<subset.length;
          if(res.more)res.next=window.malformedPage?key(part[0]):key(part.at(-1));
          if(window.cancelIndex)setTimeout(()=>document.querySelector('[data-act="endReplay"]')?.click(),0);
          break;
        }
        if(r.order==='asc')subset.reverse();
        if(r.tally||r.action==='rollup')res.matchedCount=subset.length;
        if(r.action==='rollup'){
          const counts=new Map();
          for(const i of subset)for(const path of i.topics){
            const key=JSON.stringify(path);
            counts.set(key,(counts.get(key)||0)+1);
          }
          res.items=[...counts].map(([path,count])=>({topics:JSON.parse(path),count}));
          res.more=false;break;
        }
        if(r.tally)res.tally={all:hits.length,pending:hits.filter(i=>!i.decision).length,
          accepted:hits.filter(i=>i.decision==='accepted').length,rejected:0,
          actions:hits.filter(i=>i.kind==='action').length,decisions:0,stale:0};
        res.items=subset.slice(r.offset,r.offset+r.limit);res.more=r.offset+r.limit<subset.length;break;
      }
      case 'engine':Object.assign(res,engine);break;
      case 'sessionSpeakers':
        res.items=[{speaker:'S001',total:57,eligible:53},{speaker:'unknown',total:2,eligible:0}];break;
      case 'speakerRows':
        if(r.sessionId!==id||r.speaker!=='S001'||r.limit!==25)throw Error('wrong speaker selection');
        res.items=namedRows.slice(r.offset,r.offset+r.limit);res.more=r.offset+r.limit<namedRows.length;
        res.total=namedRows.length;break;
      case 'labelSpeaker':{
        const matches=r.rows.map(v=>namedRows.find(a=>a.id===v.id&&a.startedAt===v.startedAt&&v.baseRevision===a.revision));
        if(!r.rows.length||r.rows.length>50||r.sessionId!==id||r.speaker!=='S001'||matches.some(row=>!row?.eligible))
          throw Error('ineligible selection');
        if(r.apply){
          if(window.rejectApply)res.ok=false;
          else res.count=r.rows.length;
        }else{
          res.label=r.label;res.items=matches;
          if(window.staleRows)res.items=[{...matches[0],revision:1}];
        }
        break;
      }
      case 'backupStatus':Object.assign(res,backup);break;
      case 'chooseBackup':
        if(r.consent!==true||typeof r.includeExisting!=='boolean')throw Error('Expected backup consent');
        backup={state:'copying',includeExisting:r.includeExisting,pending:2,pendingBytes:3000000,pendingUnknown:r.includeExisting?1:0,verified:1,skipped:0};
        if(r.includeExisting)Object.assign(backup,{completedSessions:2,pendingCompletions:1});
        setTimeout(()=>{backup={...backup,state:'unavailable',reason:r.includeExisting?'capture_space':undefined,skipped:1};window.atlasEvent({type:'backup'})},30);
        break;
      case 'retryBackup':backup={...backup,state:'ready',verified:3,verifiedBytes:600000,lastVerifiedAt:start,skipped:0,pending:0};break;
      case 'disableBackup':backup={state:'off'};break;
      case 'history':res.items=versions.get(r.id)||[rows.find(i=>i.id===r.id)];break;
      case 'review':{
        const n=rows.findIndex(i=>i.id===r.id);
        const history=versions.get(r.id)||[rows[n]];
        if(r.sessionId!==id||r.baseRevision!==history.length-1)return JSON.stringify({ok:false,error:'Revision conflict'});
        rows[n]={...rows[n],...r.changes,revision:history.length,originalText:history[0].text};
        versions.set(r.id,[...history,rows[n]]);res.item=rows[n];break;
      }
      case 'installEngine':engine.state='ready';break;
      case 'removeEngine':
        engine.state='absent';
        if(engine.hebrewState)Object.assign(engine,{hebrewState:'absent',hebrewEnabled:false});
        break;
      case 'installHebrew':
        if(r.consent!==true||engine.state!=='ready'||!['absent','error'].includes(engine.hebrewState))throw Error('Expected Hebrew pack consent');
        engine.hebrewState='loading';engine.hebrewEnabled=false;break;
      case 'selectHebrew':
        if(typeof r.enabled!=='boolean'||engine.state!=='ready'||engine.hebrewState!=='ready')throw Error('Cannot select unavailable pack');
        engine.hebrewEnabled=r.enabled;break;
      case 'removeHebrew':engine.hebrewState='absent';engine.hebrewEnabled=false;break;
      case 'installReview':
        if(!engine.reviewAvailable||engine.state!=='ready'||r.consent!==true)throw Error('Review consent required');
        engine.reviewState='loading';engine.reviewFallback=false;break;
      case 'removeReview':engine.reviewState='absent';engine.reviewFallback=false;break;
      case 'settings':
        if(Object.hasOwn(r,'quietCuts')){
          if(typeof state.quietCuts!=='boolean'||typeof r.quietCuts!=='boolean')throw Error('Invalid quiet setting');
          state.quietCuts=r.quietCuts;
        }
        for(const k of ['retentionDays','segmentSeconds','bitrateKbps'])if(Object.hasOwn(r,k))state[k]=r[k];
        break;
      case 'start':
        if(!r.consent)throw Error('No consent');
        setTimeout(()=>{state={...state,status:'recording',id:'new',elapsedMs:13000,savedMs:10000,muted:true};notify()},50);
        break;
      case 'pause':state.status='paused';notify();break;
      case 'resume':state.status='recording';notify();break;
      case 'stop':state.status='idle';state.id=null;notify();break;
      case 'play':state.playback={id:r.id,offsetMs:r.offsetMs,playing:true};break;
      case 'pausePlayback':if(state.playback)state.playback.playing=false;break;
      case 'auditRecording':{
        const first=window.calls.filter(c=>c.action==='auditRecording').length===1;
        res.state='checking';
        setTimeout(()=>window.atlasEvent({type:'integrity',id:r.id,report:{
          state:first?'partial':'structure_only',segments:9,checkedDigests:0,bytes:400000,durationMs:11200,gaps:1,
          inputSignal:{sampleRate:24000,inputSamples:240000,inputDurationMs:10000,zeroPacketSamples:24000,longestZeroSamples:18000,
            ...(!first?{sourceRatesHz:[48000,44100],convertedSamples:216000}:{}),
            policyObservedSamples:first?0:120000,policySilencedSamples:first?0:30000,runs:2,checkpointOnly:first},
          corruptSegments:0,preservedFragments:1,routeChanges:1,signalWarnings:2,stopReason:'process_loss'
        }}),40);
        break;
      }
      case 'export':case 'exportTimeline':case 'exportEvidence':case 'importEvidence':case 'process':break;
      case 'delete':recordings=[];break;
      default:throw Error('Unexpected action '+r.action);
    }
    return JSON.stringify(res);
  }};
}
async function restoreBridge(browser){
  const page=await pageFor(browser,360,800,true);
  const select=key=>page.locator('dialog [data-restore="'+key+'"]');
  const count=key=>page.evaluate(key=>window.calls.filter(c=>c.action===key).length,key);
  const update=(fields,emit=true)=>page.evaluate(([fields,emit])=>window.restoreTransition(fields,emit),[fields,emit]);
  const preview={state:'preview',previewId:'archive-one',startedAt:Date.UTC(2026,4,10,6),
    endedAt:Date.UTC(2026,4,10,16,15),durationMs:36000000,totalSegments:1200,totalBytes:215000000,
    requiredBytes:287000000,freeBytes:4000000000,retentionDays:30};
  await nav(page,'library');
  await click(page,'restoreArchive');
  assert.equal(await count('restoreTimeline'),0);
  assert.equal(await select('folder').count(),0,'ZIP-only bridge');
  await select('choose').click();
  assert.equal(await count('restoreTimeline'),1);
  await update({state:'checking'});
  await update(preview);
  await assertText(page,'dialog',/המקור והזמנים לא אומתו/);
  assert.equal(await page.locator('#restore-days').inputValue(),'30');
  assert.ok(await page.locator('dialog').evaluate(e=>e.scrollWidth===e.clientWidth));
  await page.screenshot({path:dir+'/restore-preview.png'});
  await dialogClick(page,'close');
  assert.equal(await count('confirmRestore'),0);
  await click(page,'language');
  await click(page,'restoreArchive');
  await assertText(page,'.restore-facts',/10:00:00.*1200.*215.0 MB.*287.0 MB/);
  await assertText(page,'dialog',/Only the timeline/);
  await page.selectOption('#restore-days','7');
  await update({previewId:'archive-two'},false);
  await select('confirm').click();
  assert.equal(await count('confirmRestore'),0);
  await assertText(page,'dialog .modal-status',/changed/);
  await page.selectOption('#restore-days','7');
  await update({freeBytes:280000000},false);
  await select('confirm').click();
  assert.equal(await count('confirmRestore'),0);
  assert.ok(await select('confirm').isDisabled());
  await assertText(page,'dialog [role=alert]',/Free some storage/);
  await update({freeBytes:4000000000},false);
  await select('recheck').click();
  assert.equal(await page.locator('#restore-days').inputValue(),'7');
  await select('confirm').press('Enter');
  assert.deepEqual(await page.evaluate(()=>window.calls.find(c=>c.action==='confirmRestore')),
    {action:'confirmRestore',consent:true,previewId:'archive-two',retentionDays:7});
  await update({segments:523,writtenBytes:96000000});
  await assertText(page,'#restore-progress',/523 \/ 1200/);
  await dialogClick(page,'close');
  await click(page,'sessionTools');
  await update({state:'completed',id:'restored-local'});
  await assertText(page,'dialog',/Manage recording/);
  await dialogClick(page,'close');
  await click(page,'restoreArchive');
  await assertText(page,'dialog',/Recording restored/);
  await select('dismiss').click();
  // Restoration time does not change the recording's original sort order.
  const restored='.session[data-session="restored-local"]';
  await assertText(page,restored,/Approximate deletion.*27 November 2026/);
  await assertText(page,restored+' .restore-origin',/Restored from ZIP.*20 November 2026.*unverified/);
  await page.locator(restored+' [data-act="sessionTools"]').click();
  await assertText(page,'dialog .restore-origin',/excluded from automatic folder backup/);
  await dialogClick(page,'close');
  for(const key of ['process','chooseBackup','play','export','delete'])assert.equal(await count(key),0);
  await click(page,'restoreArchive');
  await page.evaluate(()=>{window.refuseRestore=true});
  await select('choose').click();
  await assertText(page,'dialog .modal-status',/^Recording takes priority/);
  await page.evaluate(()=>{window.refuseRestore=false});
  await select('choose').click();
  await update({state:'failed',errorCode:'duplicate'});
  await assertText(page,'dialog',/will not be overwritten/);
  await select('dismiss').click();
  await click(page,'restoreArchive');
  await select('choose').click();
  await update({state:'checking'});
  await select('cancel').click();
  await update({state:'cancelled'});
  await select('dismiss').click();
  assert.equal(await page.locator('.session').count(),2);
  assert.equal(await count('cancelRestore'),1);
  await page.evaluate(()=>{window.withFolders=true});
  await click(page,'restoreArchive');
  await assertText(page,'dialog',/read-only access.*One recording folder inside ChronicleAtlas-v1/);
  assert.equal(await count('restoreFolder'),0);
  await select('folder').click();
  assert.deepEqual(await page.evaluate(()=>window.calls.find(c=>c.action==='restoreFolder')),{action:'restoreFolder',consent:true});
  await update({state:'checking'});
  await assertText(page,'dialog',/Checking backup receipts/);
  await update({...preview,previewId:'folder-one',unreferencedAudio:2,duplicateReceipts:1,partialReceiptRetries:3});
  await assertText(page,'dialog',/Unreferenced audio skipped2.*Duplicate receipts1/);
  await assertText(page,'dialog',/Truncated receipts matched to retries3/);
  assert.equal(await page.isChecked('#restore-partial'),false);
  assert.ok(await select('confirm').isDisabled());
  await page.locator('#restore-partial').press('Space');
  assert.ok(await select('confirm').isEnabled());
  await update({previewId:'folder-two'},false);
  await select('confirm').click();
  assert.equal(await count('confirmRestore'),1);
  assert.equal(await page.isChecked('#restore-partial'),false);
  assert.ok(await select('confirm').isDisabled());
  await dialogClick(page,'close');
  await click(page,'language');
  await click(page,'restoreArchive');
  await assertText(page,'.restore-consent',/סוף ההקלטה חסר/);
  await page.check('#restore-partial');
  await page.selectOption('#restore-days','0');
  await select('confirm').scrollIntoViewIfNeeded();
  assert.ok(await page.locator('dialog').evaluate(e=>e.scrollWidth===e.clientWidth));
  await page.screenshot({path:dir+'/restore-folder.png'});
  await select('confirm').click();
  assert.deepEqual(await page.evaluate(()=>window.calls.filter(c=>c.action==='confirmRestore').at(-1)),
    {action:'confirmRestore',consent:true,previewId:'folder-two',retentionDays:0,acceptPartial:true});
  await update({state:'completed',id:'folder-copy'});
  await select('dismiss').click();
  await assertText(page,'.session[data-session="folder-copy"] .restore-origin',/שוחזר מתיקיית גיבוי.*סוף ההקלטה חסר/);
  await click(page,'language');
  await click(page,'restoreArchive');await select('folder').click();
  await update({...preview,previewId:'complete-folder',hasEndReceipt:true,partialReceiptRetries:0});
  assert.doesNotMatch(await page.locator('dialog').textContent(),/Truncated receipts/);
  await assertText(page,'dialog',/Source and timing unverified.*Matches the recorder’s end receipt/);
  assert.equal(await page.locator('#restore-partial').count(),0);
  assert.ok(await select('confirm').isEnabled());
  await update({hasEndReceipt:false},false);
  await select('confirm').click();
  assert.equal(await count('confirmRestore'),2,'changed receipt requires another review');
  assert.equal(await page.isChecked('#restore-partial'),false);
  assert.ok(await select('confirm').isDisabled());
  await update({hasEndReceipt:true,previewId:'receipts-rechecked'});
  await select('confirm').click();
  assert.deepEqual(await page.evaluate(()=>window.calls.filter(c=>c.action==='confirmRestore').at(-1)),
    {action:'confirmRestore',consent:true,previewId:'receipts-rechecked',retentionDays:30});
  await update({state:'completed',id:'complete-folder-copy'});
  await assertText(page,'dialog',/Matches the recorder’s end receipt.*Source and timing unverified/);
  await select('dismiss').click();
  const completed='.session[data-session="complete-folder-copy"] .restore-origin';
  await assertText(page,completed,/Matches the recorder’s end receipt.*Source and timing unverified/);
  assert.doesNotMatch(await page.locator(completed).textContent(),/may be missing/);
  for(const key of ['process','chooseBackup','play','export','delete'])assert.equal(await count(key),0);
  await page.close();
}

async function replayBridge(browser){
  const page=await pageFor(browser,390,944,true);
  const status=state=>page.waitForSelector('#replay-index[data-state="'+state+'"]');
  const ready=()=>status('ready');
  const range=page.locator('#replay-range');
  const lane=name=>page.locator('.history-row').filter({hasText:name});
  const metadata=()=>page.evaluate(()=>window.calls.filter(c=>c.action==='replayIndex'));
  const total=async n=>assert.equal(await page.locator('.total').textContent(),String(n));
  await click(page,'language');
  await page.evaluate(()=>{window.repeatBoundary=true;window.largeReplayFixture()});
  await click(page,'replay');await ready();
  await total(1);
  assert.equal(await page.locator('#preview-text').textContent(),'Synthetic 0');
  const pages=await metadata();
  assert.equal(pages.length,3);
  assert.ok(pages.every(r=>r.limit===512&&!r.offset));
  assert.equal(pages[1].after[2],535000,'cursor disambiguates two simultaneous utterances');
  assert.ok(await page.evaluate(()=>document.activeElement.id==='replay-range'));
  await range.press('End');await total(1300);
  assert.equal(await lane('Studio').getAttribute('data-current'),'1300','one count per row across paths');
  assert.equal(await lane('Garden').getAttribute('data-current'),'180');
  await assertText(page,'.relation .count',/^180$/);
  await assertText(page,'#preview-text',/^Synthetic 1299$/);
  await assertText(page,'#summary-text',/^Derived 1299$/);
  assert.ok(await page.locator('#summary-state').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await assertText(page,'.paging',/1–12/);
  await assertText(page,'#readings .notice',/transcript is paged/);
  await page.evaluate(()=>scrollTo(0,0));await page.screenshot({path:dir+'/android-replay.png'});
  await click(page,'older');await total(1300);
  await assertText(page,'.paging',/13–24/);
  await assertText(page,'.excerpt:first-child blockquote',/^Synthetic 1287$/);
  await assertText(page,'#preview-text',/^Synthetic 1299$/);
  await click(page,'preview');
  await assertText(page,'dialog blockquote',/^Synthetic 1299$/);
  await dialogClick(page,'focusMinute');
  await assertText(page,'.source-target blockquote',/^Synthetic 1299$/);
  await click(page,'returnReplay');await ready();await total(1300);
  await page.evaluate(()=>{
    const r=document.querySelector('#replay-range');
    r.value=String(Number(r.min)+511000);
    r.dispatchEvent(new Event('input',{bubbles:true}));
  });
  await page.waitForFunction(()=>document.querySelector('.total')?.textContent==='513');
  await range.press('ArrowRight');await total(514);
  await range.press('ArrowLeft');await total(513);
  assert.ok(await page.evaluate(()=>window.calls.filter(c=>c.action==='query').every(c=>c.limit<=100)));
  const before=await page.evaluate(()=>window.calls.length);
  await lane('Garden').locator('.history-track').press('End');await total(180);
  await range.press('End');await total(1300);
  const seeks=await page.evaluate(n=>window.calls.slice(n),before);
  assert.equal(seeks.filter(c=>c.action==='query').length,2);
  assert.ok(seeks.filter(c=>c.action==='query').every(c=>c.limit===12),'seeking requests at most twelve full excerpts');
  assert.ok(seeks.every(c=>c.action!=='replayIndex'&&c.action!=='rollup'&&!c.tally),'seek does not rebuild native tallies');
  await click(page,'relation');await ready();await total(180);
  assert.deepEqual((await metadata()).at(-1).related,['Garden']);
  await click(page,'rootTopic');await ready();
  await range.press('Home');
  await click(page,'cumulative');await ready();await total(25);
  assert.equal(await lane('Studio').getAttribute('data-earlier'),'24');
  assert.equal(await lane('Studio').getAttribute('data-current'),'1');
  await click(page,'cumulative');await ready();
  await range.press('End');
  await click(page,'filters');
  await page.selectOption('#speaker',JSON.stringify(['native-test','S001']));
  await page.selectOption('#relevance','0.6');
  await page.locator('#filter button.primary').click();await ready();await total(325);
  const filtered=(await metadata()).at(-1);
  assert.deepEqual([filtered.sessionId,filtered.speaker,filtered.minRelevance],['native-test','S001',.6]);
  assert.equal(await lane('Garden').getAttribute('data-current'),'45');
  await page.evaluate(()=>{window.malformedPage=true;window.atlasEvent({type:'evidence'})});
  // A short, single-page selection does not expose a continuation cursor.
  await ready();await click(page,'clearRelevance');await status('unavailable');
  assert.equal(await page.locator('#topic-history').count(),0,'never present partial pages as a complete history');
  await range.press('End');await total(650);
  await click(page,'endReplay');
  await click(page,'clearSpeaker');
  await page.evaluate(()=>{window.malformedPage=false;window.denseMinuteFixture()});
  await nav(page,'library');await click(page,'sessionTranscript');await nav(page,'map');
  await click(page,'cumulative');await total(1300);
  await assertText(page,'.filters',/One recording/);
  await click(page,'replay');await ready();
  await page.evaluate(()=>{
    const r=document.querySelector('#replay-range');
    r.value=String(Number(r.min)+21*60000+28620);
    r.dispatchEvent(new Event('input',{bubbles:true}));
  });
  await page.waitForFunction(()=>document.querySelector('.total')?.textContent==='1201');
  await assertText(page,'#replay-at',/09:21:28\.620/);
  await assertText(page,'#preview-text',/^Synthetic 1199$/);
  await range.press('=');await ready();
  await range.press('=');await ready();
  await assertText(page,'.date',/09:21/);
  await assertText(page,'#preview-text',/^Synthetic 1199$/);
  await total(161);
  await click(page,'preview');await dialogClick(page,'focusMinute');
  await assertText(page,'.paging',/101–200/);
  await assertText(page,'.source-target blockquote',/^Synthetic 1199$/);
  await click(page,'returnReplay');await ready();
  await assertText(page,'#replay-at',/09:21:28\.620/);
  await assertText(page,'#preview-text',/^Synthetic 1199$/);
  await click(page,'endReplay');await click(page,'today');
  await page.evaluate(()=>{window.malformedPage=false;window.cancelIndex=true});
  const n=(await metadata()).length;
  await click(page,'replay');
  await page.waitForSelector('#replay',{state:'detached'});
  await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  assert.equal((await metadata()).length,n+1,'leaving replay cancels queued pages');
  await page.evaluate(()=>{window.cancelIndex=false;window.largeReplayFixture(20001)});
  await click(page,'replay');await status('limited');
  assert.equal((await metadata()).length,n+1,'over-budget windows use the indexed fallback immediately');
  await range.press('End');await total(20001);
  await page.close();
  console.log('Native history projection passed with simultaneous rows, shared topics, scoped voices, paging, cancellation and fallback.');
}

async function hebrewBridge(browser){
  const page=await pageFor(browser,360,800,true);
  const update=(...args)=>page.evaluate(args=>window.hebrewPack(...args),args);
  const calls=action=>page.evaluate(action=>window.calls.filter(r=>r.action===action),action);
  const mode=enabled=>page.locator('#hebrew-engine [data-act="chooseHebrew"][data-value="'+enabled+'"]');
  const fits=async(selector)=>assert.ok(await page.locator(selector).evaluate(el=>el.scrollWidth<=el.clientWidth+1),selector+' fits');
  await nav(page,'prefs');
  assert.equal(await page.locator('#hebrew-engine').count(),0,'unsupported hosts hide Hebrew mode');
  await update('absent');
  await assertText(page,'#hebrew-engine',/תחילה יש להתקין את מנוע התמלול/);
  assert.equal(await act(page,'offerHebrew').count(),0);
  await click(page,'install');await dialogClick(page,'installEngine');
  await click(page,'offerHebrew');
  await assertText(page,'dialog',/Zipformer2 66M.*Yakov Kolani.*ivrit.ai.*CC BY 4\.0.*72\.32 MB.*Hugging Face.*אנגלית וערבית/);
  await fits('dialog');
  await page.screenshot({path:dir+'/hebrew-opt-in-he.png'});
  await dialogClick(page,'close');
  assert.deepEqual(await calls('installHebrew'),[]);
  await click(page,'language');
  await click(page,'offerHebrew');
  await update('absent',false,'absent');
  await dialogClick(page,'installHebrew');
  assert.deepEqual(await calls('installHebrew'),[],'stale consent blocked');
  await update('absent',false,'ready');
  await click(page,'offerHebrew');
  await assertText(page,'dialog',/when ready.*in the queue.*no automatic language detection.*English and Arabic.*estimates/);
  await dialogClick(page,'installHebrew');
  assert.deepEqual(await calls('installHebrew'),[{action:'installHebrew',consent:true}]);
  await assertText(page,'#hebrew-engine',/Preparing.*Multilingual Whisper.*Cancel and remove/);
  await click(page,'stopHebrew');await dialogClick(page,'removeHebrew');
  await assertText(page,'#hebrew-engine',/Not installed/);
  await update('error');
  await assertText(page,'#hebrew-engine',/Error.*Download Hebrew/);
  await click(page,'offerHebrew');await dialogClick(page,'installHebrew');
  await update('ready',true);
  assert.equal(await mode(true).getAttribute('aria-pressed'),'true');
  assert.equal(await mode(true).isDisabled(),true);
  await page.setViewportSize({width:320,height:744});
  await fits('#hebrew-engine');
  await mode(false).press('Enter');
  await assertText(page,'dialog',/pack stays on the phone/);
  await dialogClick(page,'selectHebrew');
  assert.equal(await mode(false).getAttribute('aria-pressed'),'true');
  await mode(true).click();await assertText(page,'dialog',/no automatic language detection/);
  await update('ready',true);
  await dialogClick(page,'selectHebrew');
  assert.equal((await calls('selectHebrew')).length,1,'stale switch blocked');
  await update('ready',false);
  await mode(true).click();await dialogClick(page,'selectHebrew');
  assert.deepEqual(await calls('selectHebrew'),[{action:'selectHebrew',enabled:false},{action:'selectHebrew',enabled:true}]);
  assert.equal((await calls('installHebrew')).length,2);
  assert.equal((await calls('removeHebrew')).length,1);
  await page.locator('#hebrew-engine').evaluate(el=>el.scrollIntoView({block:'center'}));
  await page.screenshot({path:dir+'/hebrew-selected-en.png'});
  await nav(page,'record');
  await assertText(page,'dialog',/Hebrew only is active.*mistranscribed/);
  await dialogClick(page,'close');
  await nav(page,'map');await click(page,'inspect');
  await assertText(page,'dialog .word-estimate',/estimated from model token emissions/);
  await page.locator('.word-details summary').click();
  await page.locator('[data-act="wordClip"]').first().click();
  await assertText(page,'dialog .word-context',/estimated from model token emissions/);
  await dialogClick(page,'close');
  await nav(page,'prefs');await click(page,'language');
  assert.equal(await mode(true).getAttribute('aria-pressed'),'true','UI language does not change recognition');
  await fits('#hebrew-engine');
  await click(page,'stopHebrew');await dialogClick(page,'removeHebrew');
  await assertText(page,'#hebrew-engine',/תמלול רב־לשוני פעיל/);
  await update('ready',false);
  await click(page,'remove');await assertText(page,'dialog',/חבילת העברית תוסר/);
  await dialogClick(page,'removeEngine');
  assert.equal(await mode(true).count(),0);
  assert.equal((await calls('selectHebrew')).length,2);
  await page.close();
  console.log('Hebrew recognition opt-in, stale confirmations, switching, timing estimates and removal passed.');
}

async function reviewBridge(browser){
  const page=await pageFor(browser,360,800,true);
  const update=(...args)=>page.evaluate(args=>window.reviewPack(...args),args);
  const calls=action=>page.evaluate(action=>window.calls.filter(r=>r.action===action),action);
  await nav(page,'prefs');
  assert.equal(await page.locator('#review-engine').count(),0,'unsupported hosts hide the optional experiment');
  await update('absent');
  await assertText(page,'#review-engine',/תחילה יש להתקין את מנוע התמלול/);
  assert.equal(await act(page,'offerReview').count(),0);
  await click(page,'install');await dialogClick(page,'installEngine');
  await click(page,'offerReview');
  await assertText(page,'dialog',/NVIDIA Nemotron-3-Diarization Q8.*107 MB.*Hugging Face/);
  await page.screenshot({path:dir+'/review-opt-in-he.png'});
  await dialogClick(page,'close');
  assert.deepEqual(await calls('installReview'),[]);
  await click(page,'language');
  await click(page,'offerReview');
  await update('absent',false,'absent');
  await dialogClick(page,'installReview');
  assert.deepEqual(await calls('installReview'),[],'stale offer does not start a download');
  await update('absent',false,'ready');
  await click(page,'offerReview');
  await assertText(page,'dialog',/locally on new segments.*cannot prove identity.*memory.*heat.*delay transcription.*Standard analysis/);
  await dialogClick(page,'installReview');
  assert.deepEqual(await calls('installReview'),[{action:'installReview',consent:true}]);
  await assertText(page,'#review-engine',/Preparing.*Cancel and remove/);
  await click(page,'stopReview');await dialogClick(page,'removeReview');
  await assertText(page,'#review-engine',/Not installed/);
  await update('error',true);await assertText(page,'#review-engine',/Error.*Review failed.*Standard analysis/);
  await click(page,'offerReview');await dialogClick(page,'installReview');
  await update('ready');await assertText(page,'#review-engine',/Ready.*Remove speaker review/);
  await click(page,'remove');await assertText(page,'dialog',/speaker review pack will also be removed/);
  await dialogClick(page,'close');
  await click(page,'stopReview');await dialogClick(page,'removeReview');
  assert.equal((await calls('removeReview')).length,2);
  await nav(page,'map');
  await assertText(page,'.excerpt .review-fallback',/Standard voice analysis only/);
  await click(page,'inspect');
  await assertText(page,'dialog .review-fallback',/unavailable for this excerpt.*cannot prove identity/);
  await dialogClick(page,'close');
  await page.locator('.excerpt [data-act=inspect]').nth(1).click();
  await assertText(page,'dialog',/Experimental speaker review ran.*hypothesis/);
  await page.close();
  console.log('Optional speaker review opt-in, cancellation, error, fallback and source labels passed.');
}

async function nativeBridge(browser){
  const page=await pageFor(browser,390,844,true);
  await click(page,'language');
  await assertText(page,'.source',/On device/);
  assert.equal(await page.locator('.total').textContent(),'208');
  assert.equal(await page.locator('.node-label').first().textContent(),'Local');
  await assertText(page,'.crumbs',/topic links/);
  await click(page,'replay');
  assert.equal(await page.locator('.total').textContent(),'1');
  assert.equal(await page.locator('#preview-text').textContent(),'Example 0');
  await click(page,'nextEvent');
  assert.equal(await page.locator('#preview-text').textContent(),'Example 1');
  await page.locator('#replay-range').press('End');
  assert.equal(await page.locator('.total').textContent(),'208');
  await page.locator('#replay-range').press('Home');
  assert.equal(await page.locator('.total').textContent(),'1');
  await click(page,'endReplay');
  assert.ok(await page.evaluate(()=>window.calls.some(c=>c.order==='asc'&&c.limit===1)));
  await page.locator('.node[aria-label^="Local"]').click();
  assert.ok(await page.evaluate(()=>window.calls.some(c=>c.action==='query'&&c.topic?.[0]==='Local')));
  await click(page,'rootTopic');
  await click(page,'older');await click(page,'older');
  assert.equal(await page.locator('.total').textContent(),'208');
  await assertText(page,'.paging',/201–208/);
  assert.equal(await page.locator('.paging [data-act="older"]').first().isDisabled(),true);
  await click(page,'newer');await click(page,'newer');
  assert.equal(await page.locator('.total').textContent(),'208');
  await click(page,'showAll');
  await assertText(page,'.excerpt:last-child',/Speech detected without a transcript/);
  await assertText(page,'.excerpt:last-child',/Overlap/);
  await click(page,'listen');
  await page.waitForSelector('dialog .audit.warning');
  await assertText(page,'dialog .audit',/Partial check or recovered fragment/);
  await assertText(page,'dialog .audit',/Transcript accuracy and speaker identity remain separate/);
  await assertText(page,'dialog .input-signal',/10\.0%.*0\.75 s.*Unavailable.*last checkpoint/);
  assert.doesNotMatch(await page.locator('dialog .input-signal').textContent(),/Playback minus input/);
  assert.equal(await page.evaluate(()=>window.calls.find(c=>c.action==='play').offsetMs),108*900);
  assert.equal(await page.evaluate(()=>window.atlasBack()),true);
  await click(page,'inspect');
  await page.locator('.word-details summary').click();
  await assertText(page,'.excerpt-time',/48\.000 – .*48\.700/);
  await assertText(page,'.word-details',/1 word needs review/);
  await assertText(page,'.word-details',/ASR 94%/);
  await assertText(page,'.word-details',/82 ms overlap/);
  await assertText(page,'.word-details',/Models disagree/);
  await assertText(page,'.word-details',/Possible voices only.*S001.*S002/);
  assert.equal(await page.locator('.token-text').last().textContent(),' 108');
  assert.equal(await page.locator('.word-list .uncertain').count(),1);
  await page.screenshot({path:path.join(dir,'word-review.png')});
  await page.locator('[data-act="wordClip"]').last().click();
  assert.equal(await page.evaluate(()=>window.calls.filter(c=>c.action==='play').at(-1).offsetMs),108*900+100);
  assert.equal(await page.evaluate(()=>window.atlasBack()),true);
  assert.equal(await page.locator('.selected-word .token-text').textContent(),' 108');
  assert.equal(await page.locator('.selected-word button').evaluate(b=>b===document.activeElement),true);
  await dialogClick(page,'close');
  await click(page,'review');
  await page.fill('#review-text','Human-reviewed text');
  await page.locator('#verified').check();
  await page.fill('#review-topics','Local / Outreach\nPeople');
  await page.selectOption('#review-kind','decision');
  await page.fill('#review-project','Field');
  await page.locator('#review-relevance').press('End');
  await page.selectOption('#review-decision','accepted');
  await page.locator('#review button.primary').click();
  const update=await page.evaluate(()=>window.calls.find(c=>c.action==='review'));
  assert.equal(update.baseRevision,0);assert.equal(update.changes.verified,true);
  assert.deepEqual(update.changes.topics,[['Local','Outreach'],['People']]);
  assert.equal(update.changes.relevance,1);assert.equal(update.changes.kind,'decision');
  await assertText(page,'.source-label',/Verified transcript/);
  assert.equal(await page.locator('.excerpt .original').first().getAttribute('data-wording'),'checked');
  await click(page,'history');assert.equal(await page.locator('.revision').count(),2);
  await dialogClick(page,'close');
  await click(page,'daily');
  await assertText(page,'.daily-stat.pending bdi',/^207$/);
  await page.locator('.daily-stat.accepted').click();
  await page.locator('[data-act="kind"][data-value="decision"]').click();
  await click(page,'dayProject');
  await page.fill('#day-project','Field');
  await page.locator('#day-project-form .primary').click();
  assert.equal(await page.locator('.excerpt').count(),1);
  assert.ok(await page.evaluate(()=>window.calls.some(c=>c.action==='query'&&c.decision==='accepted'&&c.kind==='decision'&&c.project==='Field')));
  await nav(page,'record');
  assert.equal(await page.evaluate(()=>window.calls.some(c=>c.action==='start')),false);
  await dialogClick(page,'start');
  await page.waitForSelector('#saved');
  await assertText(page,'#saved',/00:00:10/);
  await assertText(page,'#silence',/No microphone signal/);
  await page.screenshot({path:path.join(dir,'simulated-recording.png')});
  await dialogClick(page,'openLive');
  await assertText(page,'.live-bar',/No microphone signal/);
  assert.equal(await page.locator('[data-act="followLive"]').getAttribute('aria-pressed'),'true');
  await page.locator('#dial').press('ArrowLeft');
  assert.equal(await page.locator('[data-act="followLive"]').getAttribute('aria-pressed'),'false','keyboard time travel leaves live follow');
  await click(page,'followLive');
  assert.equal(await page.locator('[data-act="followLive"]').getAttribute('aria-pressed'),'true');
  await click(page,'followLive');
  assert.equal(await page.locator('[data-act="followLive"]').getAttribute('aria-pressed'),'false');
  await nav(page,'record');
  await dialogClick(page,'pause');await dialogClick(page,'resume');await dialogClick(page,'stop');
  await page.waitForSelector('.session');
  await nav(page,'prefs');
  await page.locator('[data-act="retention"][data-value="7"]').click();
  await dialogClick(page,'retain7');
  assert.equal(await page.locator('[data-act="retention"].active').getAttribute('data-value'),'7');
  await page.locator('[data-act="segmentSeconds"][data-value="10"]').click();
  await page.locator('[data-act="bitrateKbps"][data-value="32"]').click();
  assert.equal(await page.locator('[data-act="retention"].active').getAttribute('data-value'),'7');
  assert.equal(await page.locator('[data-act="segmentSeconds"].active').getAttribute('data-value'),'10');
  assert.equal(await page.locator('[data-act="bitrateKbps"].active').getAttribute('data-value'),'32');
  await assertText(page,'.capture-options',/15 MB/);
  assert.equal(await page.locator('[data-act=quietCuts]').count(),0,'older hosts have fixed lengths');
  await page.evaluate(()=>window.quietAvailable());
  await assertText(page,'.capture-options',/2\.5 seconds.*All audio is kept/);
  for(const on of [true,false]){
    const mode=page.locator('[data-act=quietCuts][data-value="'+on+'"]');
    assert.equal(await mode.getAttribute('aria-pressed'),'false');
    await mode.press('Enter');
    assert.equal(await mode.getAttribute('aria-pressed'),'true');
    assert.deepEqual(await page.evaluate(()=>window.calls.filter(r=>r.action==='settings').at(-1)),{action:'settings',quietCuts:on});
    assert.equal(await page.locator('[data-act="segmentSeconds"].active').getAttribute('data-value'),'10');
  }
  await click(page,'backupConsent');
  await assertText(page,'dialog',/sync audio off this device/);
  await assertText(page,'dialog',/app cannot remove them/);
  assert.equal(await page.locator('#backup-existing').isChecked(),false);
  await page.locator('dialog .actions [data-act="close"]').click();
  assert.equal(await page.evaluate(()=>window.calls.some(c=>c.action==='chooseBackup')),false);
  for(const includeExisting of [false,true]){
    await click(page,'backupConsent');
    if(includeExisting)await page.locator('#backup-existing').check();
    await dialogClick(page,'chooseBackup');
    assert.deepEqual(await page.evaluate(()=>window.calls.filter(c=>c.action==='chooseBackup').at(-1)),
      {action:'chooseBackup',consent:true,includeExisting});
    assert.equal((await page.locator('#backup').textContent()).includes('Queued AAC audio · 3.0 MB'),!includeExisting);
    await page.waitForSelector('[data-act="retryBackup"]');
    assert.equal((await page.locator('#backup').textContent()).includes('preserve recording space'),includeExisting);
    assert.equal((await page.locator('#backup').textContent()).includes('Verified end receipts · 2'),includeExisting);
    assert.equal((await page.locator('#backup').textContent()).includes('Recordings awaiting final checks · 1'),includeExisting);
    await click(page,'retryBackup');
    await assertText(page,'#backup',/Verified segments · 3/);
    await assertText(page,'#backup',includeExisting?/Includes earlier/:/Active and future/);
    await click(page,'stopBackup');
    await dialogClick(page,'disableBackup');
    await assertText(page,'#backup',/Off/);
  }
  await click(page,'install');await dialogClick(page,'installEngine');
  await assertText(page,'#engine',/Ready/);
  await nav(page,'library');
  await click(page,'sessionTranscript');await assertText(page,'.filters',/One recording/);
  await nav(page,'library');
  await click(page,'sessionTools');
  await assertText(page,'dialog .audit',/Partial check or recovered fragment/);
  await dialogClick(page,'audit');
  await page.waitForFunction(()=>document.querySelector('dialog .audit')?.textContent.includes('structure checked only'));
  await assertText(page,'dialog .input-signal',/observed samples25\.0%/);
  await assertText(page,'dialog .input-signal',/Accepted input time00:00:10\.000.*Playable AAC duration00:00:11\.200.*Playback minus input\+1\.200 s.*excludes pauses and codec padding/);
  await assertText(page,'dialog .input-signal',/AudioRecord output rates48 · 44\.1 kHz.*Samples converted to 24 kHz216000.*hardware rate is unknown/);
  assert.equal(await page.evaluate(()=>window.calls.filter(c=>c.action==='auditRecording').length),2);
  await dialogClick(page,'close');
  await require('./names.cjs')(page,dir);
  for(const key of ['process','export','exportTimeline','exportEvidence','importEvidence']){
    await click(page,'sessionTools');await dialogClick(page,key);
  }
  await click(page,'sessionTools');await dialogClick(page,'removeSession');
  assert.equal(await page.evaluate(()=>window.calls.some(c=>c.action==='delete')),false);
  await dialogClick(page,'delete');
  assert.equal(await page.locator('.session').count(),0);
  const calls=await page.evaluate(()=>window.calls.map(c=>c.action));
  for(const key of ['settings','installEngine','pause','resume','stop','delete','export','exportTimeline','process','importEvidence','exportEvidence','pausePlayback'])
    assert.ok(calls.includes(key),key);
  await page.close();
}

(async()=>{
  fs.mkdirSync(dir,{recursive:true});
  const browser=await chromium.launch();
  try {
    await Promise.allSettled([responsive(browser),demo(browser),keyboardUI(browser),nativeBridge(browser),restoreBridge(browser),replayBridge(browser),reviewBridge(browser),
      require('./growth.cjs')(browser,pageFor,dir),require('./recap.cjs')(browser,pageFor,dir)]).then(results=>{
      for(const r of results)if(r.status==='rejected')problems.push(r.reason.stack);
    });
    await hebrewBridge(browser);
    await require('./day.cjs')(browser,pageFor,dir);
    await require('./finder.cjs')(browser,pageFor,dir);
    await require('./turns.cjs')(browser,pageFor,dir);
    await require('./catalog.cjs')(browser,pageFor,dir);
    await require('./citations.cjs')(browser,pageFor,dir);
    await require('./portable.cjs')(browser);
    assert.deepEqual(problems,[]);
    console.log('All layout, interaction and simulated bridge checks passed.');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
