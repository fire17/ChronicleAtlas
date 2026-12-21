package org.chronicleatlas.app

import java.text.Normalizer
import java.util.Locale

internal data class TopicProposal(val kind: String, val topics: List<List<String>>, val relevance: Double)

/**
 * One excerpt in, one reversible proposal out. No session state, speaker identity, generated text,
 * external inference or side effects. Stable Hebrew path labels let a mixed-language conversation
 * share one tree. Relevance is an editable ranking hint, never an acoustic or semantic probability.
 */
internal object Topics {
    private val marks = Regex("[\\u0591-\\u05BD\\u05BF\\u05C1\\u05C2\\u05C4\\u05C5\\u05C7\\u0640\\u064B-\\u065F\\u0670]")
    private val word = Regex("[\\p{L}\\p{N}]+(?:'[\\p{L}]+)?")
    private val tag = Regex("(?<![\\p{L}\\p{N}_/#])#([\\p{L}][\\p{L}\\p{M}\\p{N}_-]{0,63})(?![\\p{L}\\p{M}\\p{N}_-])")
    private val spoken = Regex("""["“”«»]""")
    private fun plain(s: String): String = marks.replace(
        Normalizer.normalize(s, Normalizer.Form.NFKC).lowercase(Locale.ROOT), ""
    ).replace('’', '\'').replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')

    private fun terms(s: String) = plain(s).split(' ').toSet()

    // The table is inverted once. New excerpts look up only the words actually present.
    private val paths = linkedMapOf(
        "עבודה/טכנולוגיה/תוכנה" to "קוד תוכנה תכנות אפליקציה אפליקציות אתר שרת שרתים גרסה קודבייס code coding software app apps server backend frontend api database databases android ios programming javascript python kotlin تطبيق تطبيقات برمجة خادم كود شيفرة",
        "עבודה/טכנולוגיה/עיצוב" to "עיצוב ממשק אבטיפוס סקיצה מעצב מעצבת ux ui prototype design interface usability wireframe sketch تصميم واجهة مخطط",
        "עבודה/טכנולוגיה/נתונים ובינה מלאכותית" to "נתונים דאטה מודל מודלים אלגוריתם אלגוריתמים תמלול דוברים dataset datasets ai ml llm models algorithm algorithms transcription diarization embedding embeddings بيانات خوارزمية نماذج نموذج ذكاء",
        "עבודה/טכנולוגיה/בדיקות ותשתיות" to "בדיקות באג באגים שגיאה קריסה תשתיות בדיקה פריסה תקלה deploy deployment infrastructure release test tests testing bug bugs crash regression benchmark qa اختبارات اختبار خطأ عطل إصدار نشر",
        "עבודה/טכנולוגיה/פרטיות ואבטחה" to "פרטיות הרשאות הרשאה אבטחה הצפנה גיבוי גיבויים privacy permissions permission security encryption backup backups خصوصية صلاحيات أمان تشفير",
        "עבודה/תכנון/פרויקטים" to "פרויקט פרוייקט פרויקטים מיזם משימה משימות דדליין לוז תכולה תכנית project projects roadmap deadline deadlines milestone milestones task tasks backlog sprint scope مشروع مشاريع مهمة مهام خطة",
        "עבודה/תכנון/צוות" to "ישיבה פגישה פגישות צוות עמיתים עובדים גיוס סדנה meeting meetings team hiring teammates workshop coordination planning اجتماع فريق زملاء توظيف",
        "עבודה/לקוחות ומוצר" to "לקוח לקוחות מוצר משתמש משתמשים הזמנה הזמנות מכירות שיווק לקוחה client clients customer customers user users product sales marketing invoice عميل عملاء زبون منتج مستخدم مستخدمين تسويق مبيعات",
        "עבודה/מחקר" to "מחקר ניסוי ניסויים תוצאות מדידה מדידות מאמר ממצאים השערה research experiment experiments paper study findings hypothesis measurements بحث تجربة تجارب نتائج قياس دراسة",
        "כספים/תקציב" to "תקציב תשלום חשבון עלויות עלות מחיר הוצאות הכנסות משכורת budget cost costs pricing price expenses invoice payment salary ميزانية تكلفة تكاليف سعر راتب دفع",
        "חיים/משפחה" to "ילדים ילד ילדה הורים משפחה אמא אבא סבא סבתא אחי אחותי family kids children parents mother father grandmother grandfather عائلة أسرة أطفال والدين أمي أبي",
        "חיים/בית וגינה" to "גינה גינון עציצים שתילה השקיה שיפוץ מטבח דירה garden plants planting irrigation apartment renovation kitchen حديقة نباتات منزل مطبخ",
        "חיים/אוכל" to "מתכון מתכונים ארוחה מסעדה בישול מרק לחם אוכל recipe dinner lunch breakfast restaurant cooking soup bread food طعام مطعم غداء عشاء وصفة خبز",
        "חיים/פנאי וטיולים" to "טיול נסיעה חופשה טיסה רכבת שביל חוף מסלול hiking trail holiday vacation flight trip beach train travel شاطئ رحلة سفر طائرة قطار",
        "חיים/בריאות וספורט" to "בריאות רופא מרפאה אימון ריצה כדורגל שינה health doctor clinic sleep exercise running football gym صحة طبيب نوم رياضة تمرين",
        "למידה/חינוך" to "חינוך לימודים שיעור שיעורים תלמידים כיתה אוניברסיטה קורס הרצאה school university students lesson lessons classroom education course lecture مدرسة جامعة طلاب تعليم درس محاضرة",
        "תרבות/רוח ומסורת" to "אמונה מסורת יהדות תפילה תורה תלמוד הלכה מקרא פילוסופיה דת religion belief tradition faith philosophy prayer judaism scripture تقاليد دين صلاة إيمان فلسفة",
        "תרבות/אמנות וספרות" to "מוזיקה מוסיקה שיר שירים ספר ספרים אמנות צילום תמונה תמונות סרט סרטים ציור music song songs book books art photography photo photos film movie novel موسيقى أغنية كتاب كتب تصوير فيلم فن",
        "טבע/סביבה" to "טבע ציפורים ציפור יער גשם אקלים סביבה גלים nature birds forest climate environment ecology waves rain طبيعة طيور مناخ بيئة أمطار غابة"
    ).entries.map { it.key.split('/') to terms(it.value) }

    private val index = buildMap<String, MutableList<Int>> {
        for ((i, path) in paths.withIndex()) for (token in path.second) {
            getOrPut(token) { mutableListOf() }.add(i)
        }
    }
    private val prefixes = listOf("וה", "בה", "לה", "שה", "מה", "ו", "ב", "ל", "ה", "ש", "وال", "بال", "ال", "لل")
    private fun categories(token: String): List<Int> {
        index[token]?.let { return it }
        if (token.length >= 4 && token[0] in '\u05d0'..'\u06ff') {
            for (prefix in prefixes) {
                if (token.startsWith(prefix) && token.length - prefix.length >= 3)
                    index[token.substring(prefix.length)]?.let { return it }
            }
        }
        return emptyList()
    }

    private val question = terms("who what why when where which how מה מי מתי מדוע כמה איך כיצד למה האם هل لماذا كيف أين متى ماذا")
    private val negative = terms("no not never cannot can't won't don't doesn't didn't wouldn't couldn't shouldn't haven't hasn't isn't aren't wasn't weren't canceled cancelled revoked cancel avoid לא אל בלי אין איני איננו לעולם ביטלנו בוטל לבטל נמנע لن لم لا ليس ليست بدون ألغي ألغينا")
    private val reported = terms("said says asked reported quoted heard told claimed אמר אמרה אמרו אמרתי שמעתי שאל ציטוט סיפר قال قالت قالوا سمعت سأل")
    private val tentative = terms("maybe perhaps might could would should if possibly probably hypothetical consider suggest propose need suppose idea ideas imagine אולי אם ייתכן אפשר כדאי צריך צריכים נוכל נניח רעיון מציע מציעה שוקלים כנראה בתנאי ربما لعل لو إذا يمكن يجب فكرة نقترح اقترح احتمال")
    private val vision = terms("vision mission aspiration חזון החזון שאיפה השאיפה رؤيتنا رؤيتي طموحنا رؤيا")
    private val agreed = terms("החלטנו החלטתי הוחלט סיכמנו הסכמנו בחרנו قررنا قررت اتفقنا اعتمدنا")
    private val verbs = terms("send check write email deliver call prepare review finish fix schedule update test post book publish submit deploy create draft share record bring design upload investigate arrange build contact confirm pay meet reply read implement translate document")
    private val ownHebrew = terms("אשלח אבדוק אכתוב אתקן אכין אקבע אעדכן אתאם אבנה אגיב אסיים אתקשר אפתח אקליט אפרסם אשתף אשלם אברר אגיש אעביר אאסוף אסדר אזמין")
    private val groupHebrew = terms("נשלח נבדוק נתקן נכין נקבע נעדכן נתאם נכתוב נבנה נסיים נתקשר נפתח נקליט נפרסם נשתף נשלם נברר נגיש נעביר")
    private val ownArabic = terms("أرسل نرسل أراجع نراجع أكتب نكتب أختبر نختبر أجهز نجهز أحدد نحدد أصلح نصلح أقدم نقدم أتصل نتصل أدفع ندفع أشارك نشارك أرفع نرفع")
    private val futureArabic = ownArabic.map { "س$it" }.toSet()

    private fun commitment(words: List<String>): Boolean {
        for ((i, token) in words.withIndex()) {
            val prev = words.getOrNull(i - 1)
            val before = words.getOrNull(i - 2)
            if (token in verbs && (prev == "i'll" || prev == "we'll" ||
                prev == "will" && (before == "i" || before == "we") ||
                prev == "to" && (before == "promise" || before == "commit") &&
                    (words.getOrNull(i-3) == "i" || words.getOrNull(i-3) == "we"))) return true
            if (token in ownHebrew || token.removePrefix("ו") in ownHebrew) return true
            if (token in groupHebrew && prev == "אנחנו") return true
            if (token in futureArabic || token in ownArabic && prev == "سوف") return true
        }
        return false
    }

    private fun kind(raw: String, words: List<String>, distinct: Set<String>): String {
        if (words.isEmpty()) return "note"
        val first = words.first()
        val line = words.joinToString(" ", " ", " ")
        fun has(vararg phrases: String) = phrases.any { line.contains(" $it ") }
        if ('?' in raw || '؟' in raw || first in question ||
            has("can you", "could you", "will you", "did we", "do we", "shall we", "would you", "is it")) return "question"
        if (distinct.any { it in negative || it in reported } || spoken.containsMatchIn(raw) ||
            has("ما راح", "ما رح", "ולא", "שלא", "בדיחה", "for example", "לדוגמה", "مثلا")) return "note"
        if (distinct.any { it in vision } ||
            has("our goal", "long term", "we envision", "המטרה שלנו", "היעד שלנו", "לטווח ארוך", "هدفنا", "بعيد المدى")) return "vision"
        if (distinct.any { it in tentative } ||
            has("we can", "i can", "i think", "אני חושב", "אני חושבת", "במידה ש", "من الممكن")) return "idea"
        if (distinct.any { it in agreed } ||
            has("we decided", "i decided", "we agreed", "we chose", "we have decided", "we've decided", "we settled on")) return "decision"
        if (commitment(words)) return "action"
        return "note"
    }

    fun propose(text: String): TopicProposal {
        // A future verb at the start of a truncated sentence cannot establish a commitment.
        val clipped = text.length > 8192
        val normalized = plain(text.take(8192))
        // A tag is an explicit pointer. Do not treat its text as a spoken promise or a second topic.
        val result = linkedSetOf<List<String>>()
        for (match in tag.findAll(normalized)) {
            val label = match.groupValues[1]
            if (label.length <= 80) result.add(listOf("תגיות", label))
            if (result.size == 3) break
        }
        val hasTag = result.isNotEmpty()
        val prose = if ('#' in normalized) tag.replace(normalized, " ") else normalized
        val tokens = word.findAll(prose).map { it.value }.toList()
        if (tokens.isEmpty() && !hasTag) return TopicProposal("note", listOf(listOf("שיחה")), 0.0)
        val distinct = tokens.toSet()
        val scores = IntArray(paths.size)
        for (token in distinct) for (id in categories(token)) scores[id]++
        val ranked = scores.indices.filter { scores[it] > 0 }.sortedByDescending { scores[it] }
        for (i in ranked) {
            if (result.size == 8) break
            result.add(paths[i].first)
        }
        val kind = if (clipped) "note" else kind(prose, tokens, distinct)
        val base = when (kind) {
            "action", "decision" -> 0.88
            "vision" -> 0.78
            "idea" -> 0.62
            "question" -> 0.48
            else -> if (result.isEmpty()) 0.20 else 0.40
        }
        val extra = (if (hasTag) 0.06 else 0.0) + minOf(2, ranked.size) * 0.03
        if (result.isEmpty()) result.add(listOf("שיחה"))
        return TopicProposal(kind, result.toList(), minOf(0.98, base + extra))
    }
}
