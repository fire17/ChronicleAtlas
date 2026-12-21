package org.chronicleatlas.app

import org.json.JSONArray
import org.json.JSONObject

/** Manual text partitions on a single immutable evidence key. Offsets use UTF-16,
 * as in a JS string. No acoustic or word timestamps are inferred from a split. */
internal object SpeakerTurns {
    private val reserved = Regex("(?:[sS][0-9]{3,6}|unknown)", RegexOption.IGNORE_CASE)
    private const val opening = "\"'([{«‹‘“‚„׳״"
    private fun space(c:Char) = c in '\t'..'\r' || c in " \u0085\u00a0\u1680\u2028\u2029\u202f\u205f\u3000" ||
        c in '\u2000'..'\u200a'
    private fun visibleBase(cp:Int):Boolean = when (Character.getType(cp)) {
        in 1..5, in 9..11, in 25..28 -> true // Unicode letters, numbers and symbols
        else -> false
    }
    private fun complete(s:String) {
        var i=0
        while (i<s.length) {
            val cp=s.codePointAt(i)
            require(cp !in 0xd800..0xdfff)
            i+=Character.charCount(cp)
        }
    }
    private fun validLabel(label:String) {
        require(label.length in 1..80 && !space(label.first()) && !space(label.last()))
        complete(label)
        require(label.indices.any { visibleBase(label.codePointAt(it)) })
        require(!reserved.matches(label) && label.none { c ->
            c.isISOControl() || c in "\u061c\u200e\u200f\ufeff" ||
                c in '\u2028'..'\u202e' || c in '\u2066'..'\u2069'
        })
    }

    /** A split belongs before an entire token and any attached opening quotes.
     * Disallow punctuation-only and mark-only fragments as a new utterance. */
    private fun starts(text:String):Set<Int> {
        require(text.length in 1..8192)
        complete(text)
        var seen=false
        val valid=mutableSetOf(0)
        for (i in text.indices) {
            if (space(text[i]) || i>0 && !space(text[i-1])) continue
            var base=i
            while (base<text.length && text[base] in opening) base++
            if (base<text.length && visibleBase(text.codePointAt(base))) {
                if (seen) valid.add(i)
                seen=true
            }
        }
        return valid
    }

    private fun set(row:JSONObject,turns:JSONArray,source:String) {
        require(turns.length() in 2..16)
        val valid=starts(row.getString("text"))
        val clean=JSONArray()
        var last=-1
        var prior=""
        for (i in 0 until turns.length()) {
            val turn=turns.getJSONObject(i)
            require(turn.length()==2)
            val start=turn.get("start")
            require(start is Int && start in valid && start>last && (i!=0 || start==0))
            val label=turn.get("speaker")
            require(label is String && label!=prior)
            validLabel(label)
            clean.put(JSONObject().put("start",start).put("speaker",label))
            last=start
            prior=label
        }
        row.put("speakerTurns",clean).put("speaker","unknown").put("attribution",source)
    }

    fun edit(row:JSONObject,changes:JSONObject) {
        if (row.has("speakerTurns") || changes.has("speakerTurns"))
            require(!changes.has("speaker") && !changes.has("text"))
        if (!changes.has("speakerTurns")) return
        val turns=changes.getJSONArray("speakerTurns")
        if (turns.length()==0) {
            require(row.has("speakerTurns"))
            row.remove("speakerTurns")
            row.put("speaker","unknown").put("attribution","insufficient")
        } else set(row,turns,"user_turns")
    }

    fun attachImported(src:JSONObject,row:JSONObject) {
        if (!src.has("speakerTurns")) return
        require(src.getString("text")==row.getString("text"))
        require(src.getString("speaker")=="unknown" && src.getString("attribution") in setOf("user_turns","imported_turns"))
        set(row,src.getJSONArray("speakerTurns"),"imported_turns")
    }
}
