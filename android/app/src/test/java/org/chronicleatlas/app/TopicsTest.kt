package org.chronicleatlas.app

import org.junit.Assert.*
import org.junit.Test

class TopicsTest {
    private fun expects(kind: String, vararg lines: String) {
        for (line in lines) assertEquals("Unexpected proposal for synthetic line <$line>", kind, Topics.propose(line).kind)
    }

    @Test fun explicitFirstPersonCommitmentsAcrossScripts() {
        expects("action",
            "I will send the draft tomorrow.", "I’ll review the server logs.",
            "We'll publish a draft.", "I promise to call on Friday.", "We commit to deliver the project.",
            "אֶשְׁלַח את השרטוט מחר.", "אנחנו נכתוב את הקוד.", "מחר אבדוק את השרת.",
            "سَأُرْسِلُ الملخص غدا.", "سوف أراجع المشروع.", "سنختبر التطبيق.")
    }

    @Test fun doNotInventAnOwnerOrTreatPredictionsAsPromises() {
        expects("note",
            "She will design the cover.", "It will rain.", "I will be late.", "The team sent the update.",
            "The contract says that we will submit the draft.", "The email was sent.", "A deadline.",
            "המסמך נשלח אתמול.", "היא תשלח את האימייל.", "יש פגישה.", "سيرسل التقرير.", "تم إرسال الخطة.")
    }

    @Test fun negatedOrQuotedCommitmentsAreNotTasks() {
        expects("note",
            "I will not submit the proposal.", "No, I won't send the file.", "We didn't decide on a deadline.",
            "I will send it, but not today.", "I will never post that.", "They said we'll deliver it.",
            "She wrote “I will send the sample.”", "For example, I'll write a note.",
            "לא אשלח את הקובץ.", "אמרתי שאשלח.", "היא אמרה אשלח.", "החלטנו שלא לפרסם.",
            "لن أرسل التقرير.", "قال سأرسل المشروع.", "لا، قررنا الانتظار.")
    }

    @Test fun distinguishHypotheticalsIdeasAndRequests() {
        expects("idea",
            "Maybe I will write a note.", "If it works I will email the draft.",
            "We should review the design.", "I could send the plan.", "I think I'll send this.",
            "אם נספיק אשלח את הקוד.", "אולי נבנה גרסה.", "צריך לשקול פגישה.",
            "ربما سأرسل الخطة.", "لو قررنا تغيير المشروع", "يجب مراجعة الميزانية")
        expects("question",
            "What if I send it?", "Can you review it", "How much does it cost?", "Did we decide on a release?",
            "האם אשלח מחר", "אולי ניפגש?", "هل نراجع المشروع", "سأرسل الملف؟")
    }

    @Test fun decisionsAndVisionsNeedAnExplicitCue() {
        expects("decision",
            "We decided to use the new design.", "We've decided to use paper.", "We agreed on Friday.",
            "הוחלט לשמור את הגרסה.", "סיכמנו על יום חמישי.", "اتفقنا على الموعد.", "قررنا تغيير التصميم.")
        expects("vision",
            "Our goal is to make the studio accessible.", "Long-term plans for learning.",
            "החזון שלנו הוא מקום פתוח לכולם.", "המטרה שלנו היא להקשיב.", "رؤيتنا هي التعلم للجميع.")
        expects("note", "We discussed a decision.", "A revision of the design.", "שוחחנו על השאלה.")
    }

    @Test fun stableMultilingualTopicIdsAndMultiParentEvidence() {
        val a = Topics.propose("I will test the app design for the project.")
        val b = Topics.propose("אבדוק את העיצוב באפליקציה לפרויקט.")
        val c = Topics.propose("سأختبر التصميم في التطبيق للمشروع.")
        for (proposal in listOf(a,b,c)) {
            assertTrue(proposal.topics.contains(listOf("עבודה","טכנולוגיה","תוכנה")))
            assertTrue(proposal.topics.contains(listOf("עבודה","טכנולוגיה","עיצוב")))
            assertTrue(proposal.topics.contains(listOf("עבודה","תכנון","פרויקטים")))
        }
        val mixed = Topics.propose("הילדים דיברו על music ועל الميزانية בפרויקט.")
        assertTrue(mixed.topics.contains(listOf("חיים","משפחה")))
        assertTrue(mixed.topics.contains(listOf("תרבות","אמנות וספרות")))
        assertTrue(mixed.topics.contains(listOf("כספים","תקציב")))
        assertTrue(mixed.topics.contains(listOf("עבודה","תכנון","פרויקטים")))
    }

    @Test fun explicitTagsAreBoundedAndDeduplicated() {
        val result = Topics.propose("#Forest #forest #שלום #تجربة #four #five C# x#bad")
        assertEquals(listOf(listOf("תגיות","forest"),listOf("תגיות","שלום"),listOf("תגיות","تجربة")),result.topics)
        assertEquals(listOf(listOf("תגיות","project")), Topics.propose("#Project").topics)
        assertEquals("note", Topics.propose("#אשלח #I #will #send").kind)
        assertEquals("action", Topics.propose("#idea I'll review the code.").kind)
        assertFalse(Topics.propose("C# foo#bar https://example.test/#demo").topics.any { it.first()=="תגיות" })
        val full = Topics.propose("code design research salary family project test security book school garden art beach")
        assertEquals(8, full.topics.size)
        assertEquals(full.topics.size, full.topics.distinct().size)
    }

    @Test fun noPartialWordOrUnsupportedLanguageClaims() {
        val misc = Topics.propose("Happy accident. Codec serverless booking applications biography.")
        assertEquals(listOf(listOf("שיחה")), misc.topics)
        for (line in listOf("", "  ", "…", "🛰")) {
            val row = Topics.propose(line)
            assertEquals(0.0,row.relevance,0.0)
            assertEquals("note",row.kind)
        }
        expects("note", "今日は", "I will email " + "a".repeat(8300)+" unless we cancel")
    }

    @Test fun boundedDeterministicAndIsolated() {
        val rows = listOf("Nothing special", "We decided to review the design.", "אבדוק את הפרויקט #ים",
            "سأرسل التقرير.", "Maybe", "פרויקט פרויקט פרויקט", "")
        val first = rows.map { Topics.propose(it) }
        repeat(80) { pass ->
            for ((i, raw) in rows.withIndex()) {
                val proposal = Topics.propose(raw)
                assertEquals("pass $pass", first[i], proposal)
                assertTrue(proposal.relevance in 0.0..1.0)
                assertTrue(proposal.topics.size in 1..8)
                assertTrue(proposal.topics.all { it.size in 1..6&&it.all { s->s.length in 1..80 } })
            }
        }
        assertTrue(first[1].relevance>first[0].relevance)
        assertEquals(Topics.propose("פרויקט"),Topics.propose("פרויקט פרויקט פרויקט"))
    }
}
