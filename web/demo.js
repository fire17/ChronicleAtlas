'use strict';
// Entirely fictional scripts. The labels are localized. A source line is never translated.
function createAtlasDemo(english) {
  const pick=(he,en)=>english?en:he;
  const roots={
    work:pick('סטודיו','Studio'), garden:pick('הגינה','Garden'),
    coast:pick('החוף','Coast'), culture:pick('תרבות','Culture'),
    audio:pick('צלילים','Sounds'), idea:pick('קונספט','Concept'),
    design:pick('עיצוב','Design'), production:pick('הפקה','Production'),
    birds:pick('ציפורים','Birds'), water:pick('השקיה','Irrigation'),
    plants:pick('שתילה','Planting'), field:pick('סיור','Field trip'),
    photo:pick('צילום','Photos'), book:pick('ספרים','Books'), music:pick('מוזיקה','Music')
  };
  const project=pick('מפת גאות','Tide map');
  const people=[pick('קול א׳','Voice A'),pick('קול ב׳','Voice B'),pick('קול ג׳','Voice C')];
  // minute of day, anonymous voice, path, classification, exact line, derived interpretation
  const scenes=[
    [462,2,'garden/plants','note','את העציצים האלה שמתי בצל, ליד הדלת.','העברת עציצים לצל','Pots moved into shade'],
    [465,0,'garden/water','action','אני אבדוק את הטפטפת אחרי הצהריים.','בדיקת הטפטפת אחר הצהריים','Check the drip line in the afternoon'],
    [509,1,'coast/birds','note','שמעתי שלוש שריקות קצרות ואז שקט.','תצפית בשירת ציפורים','A short sequence of bird calls'],
    [514,2,'coast/field','question','نرجع للشاطئ قبل الغروب؟','הצעה לחזור לחוף לפני השקיעה','Return to the beach before sunset?'],
    [542,0,'work/idea/audio','idea','אולי נתחיל את המפה דווקא מהצליל של הגלים.','פתיחה של מפת גאות בצלילי ים','Open the tide map with the sound of waves'],
    [543,1,'work/design','decision','Yes, let’s keep the background dark and use a single gold line.','רקע כהה וקו זהב יחיד','Dark background with one gold line'],
    [544,2,'work/production','action','אני אשלח את הסקיצה עד יום חמישי.','שליחת הסקיצה עד יום חמישי','Send the sketch by Thursday'],
    [544,0,'work/production','question','רגע, איזו גרסה?','בירור גרסת הסקיצה','Clarify which version to send'],
    [547,1,'work/design','idea','It could change with the tide, even when nobody touches it.','תנועה אוטומטית לפי הגאות','Animate the map with the tides'],
    [573,0,'work/idea/audio','action','בדרך הביתה אקליט דקה של גלים.','הקלטת דקה של גלים','Record one minute of waves'],
    [631,2,'coast/photo','note','העדשה קצת התכסתה במלח, רואים את זה בתמונה.','מלח על העדשה','Sea salt blurred the lens'],
    [680,1,'culture/book','idea','מה אם נעשה ערב קריאה קטן בחצר?','ערב קריאה בחצר','A courtyard reading night'],
    [702,0,'garden/plants','note','לפני שבוע עוד לא היו פה פרחים.','תחילת פריחה','The first flowers appeared'],
    [768,1,'work/production','decision','נפל בחלקנו יום יפה. נצלם היום במקום בשבוע הבא.','הקדמת הצילום להיום','Move the shoot to today'],
    [832,0,'coast/field','action','I’ll mark the spot on the trail where the wind quiets down.','סימון נקודה שקטה בשביל','Mark a sheltered spot on the trail'],
    [835,1,'coast/photo','idea','בצילום הבא אפשר להשאיר יותר שמיים.','יותר שמיים בתצלום הבא','Leave more sky in the next photo'],
    [893,1,'garden/water','question','هل تحتاج النباتات إلى ماء اليوم؟','צורך בהשקיה היום','Do the plants need water today?'],
    [943,0,'work/design','note','הקו על המפה סוף סוף זז עם המים.','תנועת הקו לפי המים פועלת','The line now moves with the water'],
    [1052,1,'culture/music','vision','החזון שלנו הוא גינה של מוזיקה שפתוחה לכל מי שעובר כאן.','גינת מוזיקה פתוחה לכולם','Create an open music garden'],
    [1116,0,'culture/book','action','מחר אחזיר את הספר לספרייה.','החזרת הספר לספרייה מחר','Return the book tomorrow']
  ];
  const pivot=new Date(2026,5,18,9,4,0).getTime();
  const items=[];
  const offsets=[-371,-118,-35,-7,-5,-3,-2,-1,0,1,2,3,14,32,100];
  offsets.forEach((day,index)=>{
    scenes.forEach(([minute,voice,path,kind,text,he,en],i)=>{
      if(day && (i+index*3)%scenes.length!==index%scenes.length &&
         (i*7+index*13)%17>3) return;
      const startedAt=new Date(2026,5,18+day,0,minute,i===7?9:6).getTime();
      const topics=[path.split('/').map(k=>roots[k])];
      if([4,9,13].includes(i))topics.push([roots.coast,i===13?roots.photo:roots.field]);
      items.push({
        id:'sample-'+index+'-'+i,sessionId:'sample-'+index,startedAt,endAt:startedAt+4500,
        speaker:people[voice],verified:i%4!==3,confidence:i===7?.52:.95,overlap:i===6||i===7,
        text,topics,kind,summary:pick(he,en),project:path.startsWith('work')?project:'',
        relevance:[.32,.77,.95][i%3],demo:true,decision:[6,13].includes(i)?'accepted':i===14?'rejected':undefined
      });
    });
  });
  return {pivot,items};
}
