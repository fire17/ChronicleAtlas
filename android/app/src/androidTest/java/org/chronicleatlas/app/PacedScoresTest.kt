package org.chronicleatlas.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PacedScoresTest {
    private val first = "We should meet in the park on Saturday morning."
    private val second = "I will bring some water for everyone."

    private fun item(text: String, start: Int, end: Int, speaker: String = "S001") =
        JSONObject().put("start_ms",start).put("end_ms",end).put("text",text)
            .put("speaker",speaker).put("timing","window")

    @Test fun untimedMergeHasNoInventedSecondOnsetOrSecondVoice() {
        val score = PacedScores(1,720000L,6000,96000L,true)
        score.add(item("$first $second",250,7500),0)
        val result = score.summary()
        check(result.getInt("mergedKeywordRows") == 1 && result.getInt("tokenEdits") == 0)
        check(result.getInt("matchedClipStarts") == 1 && result.getInt("matchedWordClipStarts") == 0)
        check(result.getInt("assignedMatchedTokens") == 16 && result.getInt("consistentAssignedTokens") == 9)
    }

    @Test fun timedMergeCanContributeTwoOpeningsWithOneSpeakerLabel() {
        val score = PacedScores(1,720000L,6000,96000L,true)
        val phrases = first.split(' ')+second.split(' ')
        val words = JSONArray()
        for ((i,word) in phrases.withIndex()) {
            val at = if (i < 9) 250+i*200 else 4250+(i-9)*200
            words.put(item(if (i == 0) word else " $word",at,at+200))
        }
        val row = item("$first $second",250,5650).put("timing","whisper-dtw-base-v1").put("words",words)
        score.add(row,0)
        val result = score.summary()
        check(result.getInt("mergedKeywordRows") == 1 && result.getInt("timedTokens") == 16)
        check(result.getInt("matchedWordClipStarts") == 2 && result.getInt("clipStartDeltaP95Ms") == 0)
        check(result.getInt("consistentAssignedTokens") == 9)
        words.getJSONObject(1).put("speaker","unknown")
        check(runCatching { score.add(row,0) }.isFailure)
        words.getJSONObject(1).put("speaker","S001").put("start_ms",449)
        check(runCatching { score.add(row,0) }.isFailure)
        words.getJSONObject(1).put("start_ms",450).put("text"," should change")
        check(runCatching { score.add(row,0) }.isFailure)
    }

    @Test fun repeatCrossesRecordingBoundariesAndUnknownStaysUnassigned() {
        val score = PacedScores(2,720000L,6000,96000L,true)
        score.add(item(first,250,3300),0)
        score.add(item(second,4250,7200,"S002"),0)
        score.add(item("We should",30250,31000),2)
        score.add(item("meet in the park on Saturday morning.",31000,33200),3)
        score.add(item(second,34255,37200,"unknown"),3)
        val result = score.summary()
        check(result.getInt("tokenEdits") == 0 && result.getInt("matchedTokens") == 32)
        check(result.getInt("matchedClipStarts") == 4 && result.getInt("clipStartDeltaP95Ms") == 5)
        check(result.getInt("assignedMatchedTokens") == 25 && result.getInt("consistentAssignedTokens") == 25)
    }

    @Test fun independentSignalOffsetsTrackClockDrift() {
        val score = PacedScores(2,720000L,0,96000L,true,longArrayOf(1200,29300))
        score.add(item(first,1200,4000),0)
        score.add(item(second,5200,7500,"S002"),0)
        score.add(item(first,29300,32000),0)
        score.add(item(second,33300,36500,"S002"),1)
        val result = score.summary()
        check(result.getInt("tokenEdits") == 0 && result.getInt("matchedTokens") == 32)
        check(result.getInt("matchedClipStarts") == 4 && result.getInt("clipStartDeltaP95Ms") == 0)
    }

    @Test fun omissionInsertionAndAdjacentRepeatAreDistinguished() {
        val score = PacedScores(1,720000L,6000,96000L,true)
        score.add(item("We $first",480,3500),0)
        score.add(item("I will bring some water for",3900,7000,"S002"),0)
        val result = score.summary()
        val edits = result.getJSONObject("edits")
        check(result.getInt("tokenEdits") == 2 && edits.getInt("insertions") == 1)
        check(edits.getInt("omissions") == 1 && edits.getInt("substitutions") == 0)
        check(edits.getInt("adjacentDuplicateInsertions") == 1 && edits.getInt("closingOmissions") == 1)
        check(result.getInt("clipStartsEarly200Ms") == 1)
    }

    @Test fun lateOpeningAndSubstitutionDoNotCreateOmissions() {
        val score = PacedScores(1,720000L,6000,96000L,true)
        score.add(item("They should meet in the park on Saturday morning.",250,3400),0)
        score.add(item(second,4900,7250,"S002").put("acousticReview",true),0)
        val result = score.summary()
        val edits = result.getJSONObject("edits")
        check(edits.getInt("openingSubstitutions") == 1 && edits.getInt("omissions") == 0)
        check(result.getInt("clipStartsLate200Ms") == 1 && result.getInt("reviewedRows") == 1)
    }

    @Test fun duplicatesDetectedOnlyInEntirelyInactiveWindows() {
        val score = PacedScores(1,720000L,6000,96000L,true,fixtureSamples=180000,
            windows=listOf(0L until 10000L,10000L until 20000L,20000L until 30000L))
        score.add(item(first,250,3400),0)
        score.add(item(second,4250,7000,"S002"),0)
        score.add(item("We should meet",12999,13800,"unknown").put("reviewFallback",true),1)
        val result = score.summary()
        val silence = result.getJSONObject("silence")
        check(silence.getInt("silentWindows") == 2 && silence.getInt("silentWindowsWithWords") == 1)
        check(silence.getInt("silentWindowTokens") == 3 && silence.getInt("silentWindowsRepeatingPriorTrigram") == 1)
        check(result.getInt("fallbackRows") == 1)
    }

    @Test fun labelSwapCostsOneRepeatedPairUnderSingleSessionAssignment() {
        val score = PacedScores(2,720000L,6000,96000L,false)
        score.add(item(first,250,3300),0)
        score.add(item(second,4250,7200,"S002"),0)
        score.add(item(first,30250,33300,"S002"),1)
        score.add(item(second,34250,37200),1)
        score.add(item("unmatched",60250,60300),2)
        val result = score.summary()
        check(result.getInt("tokenEdits") == 1 && result.getInt("matchedTokens") == 32)
        check(result.getInt("assignedMatchedTokens") == 32 && result.getInt("consistentAssignedTokens") == 16)
    }
}
