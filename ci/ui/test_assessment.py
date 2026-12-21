"""Synthetic markers only. No recordings, network or personal material."""
from copy import deepcopy
import gzip
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from portable import annotate, assessment as score, atlas_html as atlas, voice_map

SECRET = "OMITTED_SYNTHETIC"
LABELS = [SECRET + str(n) for n in range(3)]


def span(a, b, *voices, **options):
    return dict({"startMs": a, "endMs": b, "voices": list(voices), "remote": False, "uncertain": False,
                 "unknown": False, "nonSpeech": False, "confidence": 1}, **options)


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP"))
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.src, self.checks = self.root / "Atlas.html", self.root / "checks.jsonl.gz"
        self.plan = dict(schema=annotate.PLAN, anchors=[1, 2, 3, 4, 5, 6, 7, 8, 9])
        self.split = dict(schema=score.SPLIT, reference=[1, 2], heldOut=[3, 4, 6, 7], challenge=[5, 8, 9])
        self.rows = []
        self.lines = [dict(schema="atlas-voice-map/1", sessionId=SECRET, voices=LABELS)]
        self.row((0, 1000, 0, 0))
        self.row((0, 1000, 1, 1))
        self.row((0, 300, 1, -1), (300, 700, 0, 0), (700, 900, -1, 0), (None, None, -1, -1))
        self.row((0, 1000, 2, 2))
        self.row((0, 150, 0, -2), (50, 200, 1, -2), (200, 350, 1, 1), (350, 500, 0, 0))
        self.row((0, 1000, 1, 1))
        self.row((0, 1000, 1, 1), duration=23000)
        self.row((0, 1000, 0, 0))
        self.row((None, None, -1, -1))
        self.write_snapshot()
        self.write_checks()
        self.draft = self.make_export()

    def row(self, *parts, duration=1000):
        n = len(self.rows)
        base = n * 30000
        words, checks = [], []
        for a, b, old, new in parts:
            record = dict(text=SECRET + " ", speaker=LABELS[old] if old >= 0 else "unknown")
            if a is not None:
                record.update(start_ms=base + a, end_ms=base + b)
            words.append(record)
            reason = ("timing" if a is None else "overlap" if new == -2 else "conflict" if new == -1
                      else "consistent" if new == old else "additional")
            checks.append([new, reason, 1, 0, 1, []])
        at = 1_800_000_000_000 + base
        row = dict(sessionId=SECRET, id=SECRET+str(n), startedAt=at, endAt=at+duration,
                   offsetMs=base, part=1, partOffsetMs=base, text="".join(w["text"] for w in words),
                   speaker=SECRET, topics=[[SECRET]], words=words)
        self.rows.append(row)
        self.lines.append(dict(signature=voice_map.signature(row), checks=checks))

    def write_snapshot(self):
        source = self.root / "fake.jsonl"
        source.write_text("\n".join(map(json.dumps, self.rows)))
        media = self.root / "parts.json"
        media.write_text(json.dumps([dict(sessionId=SECRET, part=1, basename=SECRET+".wav",
                                          bytes=10000, sha256="a"*64)]))
        atlas.build(source, self.src, media=media, include_words=True, force=True)

    def write_checks(self):
        with gzip.open(self.checks, "wt") as stream:
            stream.write("\n".join(map(json.dumps, self.lines))+"\n")

    def make_export(self):
        payload = annotate.assemble(self.src, self.plan)
        sections = [
            [span(0, 1000, "V01")], [span(0, 1000, "V02")], [span(0, 1000, "V01")],
            [span(0, 1000, "V03")],
            [span(0, 200, "V01", "V02"), span(200, 350, "V02", remote=True),
             span(350, 500, nonSpeech=True), span(500, 650, "V01", unknown=True),
             span(650, 800, "V01", uncertain=True), span(800, 900, "V02", confidence=.4)],
            [], [], [span(0, 500, "V01")], [span(0, 1000, "V02")],
        ]
        samples = []
        for s, spans in zip(payload["samples"], sections, strict=True):
            end = spans[-1]["endMs"] if spans else 0
            gaps = [dict(startMs=end, endMs=s["sourceDurationMs"])] if end < s["sourceDurationMs"] else []
            status = "skipped" if s["anchor"] == 6 else "pending" if not spans else "partial" if gaps else "saved"
            data = {k: s[k] for k in ("anchor", "signature", "durationMs", "sourceDurationMs")}
            samples.append(dict(data, status=status, uncovered=gaps, spans=spans))
        return dict(schema=annotate.DRAFT, setSignature=payload["setSignature"],
                    roster=["V01", "V02", "V03"], samples=samples)

    def evaluate(self):
        return score.assess(self.src, self.plan, self.draft, self.split, voice_map=self.checks)

    def test_frozen_assignment(self):
        result = self.evaluate()
        self.assertEqual(result["alignment"]["fixedPairs"], 2)
        self.assertEqual(result["alignment"]["fixedMs"], 2000)
        held = result["groups"]["heldOut"]
        self.assertEqual(held["samples"]["pending"], 1)
        self.assertEqual(held["samples"]["skipped"], 1)
        self.assertEqual(held["referenceTimeMs"]["unreviewed"], 24000)
        self.assertEqual(held["referenceTimeMs"]["beyondClip"], 1000)
        old = held["systems"]["initial"]["single"]
        checked = held["systems"]["checked"]["single"]
        keys = ("eligibleMs", "assignedMs", "correctMs", "wrongMs", "unmappedMs", "abstainedMs", "noTimedWordMs")
        self.assertEqual([old[k] for k in keys], [2000, 1700, 400, 300, 1000, 200, 100])
        self.assertEqual([checked[k] for k in keys], [2000, 1600, 600, 0, 1000, 300, 100])
        self.assertAlmostEqual(old["errorAmongResolved"], 300 / 700)
        self.assertEqual(checked["errorAmongAssignedLower"], 0)
        self.assertEqual(checked["errorAmongAssignedUpper"], 1000 / 1600)
        self.assertEqual(held["systems"]["initial"]["singleWords"]["eligibleWords"], 4)
        self.assertEqual(held["wordCounts"]["noTiming"], 1)
        self.draft["samples"][2]["spans"][0]["voices"] = ["V02"]
        self.draft["samples"][3]["spans"][0]["voices"] = ["V01"]
        self.draft["samples"][4]["spans"][0]["voices"] = ["V01", "V03"]
        altered = self.evaluate()
        self.assertEqual(result["alignment"], altered["alignment"])
        self.assertEqual(result["groups"]["reference"], altered["groups"]["reference"])
        self.assertEqual(altered["groups"]["heldOut"]["systems"]["initial"]["single"]["correctMs"], 300)

    def test_boundaries_overlap_and_unknown(self):
        group = self.evaluate()["groups"]["challenge"]
        t = group["referenceTimeMs"]
        self.assertEqual([t[k] for k in ("source", "unreviewed", "uncertain", "lowConfidence",
                                         "unknown", "nonSpeech", "remoteSingle", "single", "overlap")],
                         [3000, 600, 150, 100, 150, 150, 150, 1500, 200])
        old, new = group["systems"]["initial"], group["systems"]["checked"]
        self.assertEqual(old["overlap"]["partialSetMs"], 100)
        self.assertEqual(old["overlap"]["correctMs"], 100)
        self.assertEqual(new["overlap"]["overlapFlagMs"], 200)
        self.assertEqual(new["overlap"]["abstainedMs"], 200)
        self.assertIsNone(new["overlap"]["errorAmongResolved"])
        self.assertEqual(old["remoteSingle"]["correctMs"], 150)
        self.assertEqual(old["nonSpeech"]["falseAssignmentRate"], 1)
        self.assertEqual(old["single"]["noTimedWordMs"], 1000)
        self.assertEqual(old["single"]["correctMs"], 500)
        self.assertEqual(old["singleWords"]["eligibleWords"], 0)
        self.assertEqual(group["wordCounts"]["crossesBoundary"], 1)

    def test_insufficient_reference(self):
        for sample in self.draft["samples"][:2]:
            sample["spans"] = [span(0, 500, "V01"), span(500, 1000, "V02")]
        result = self.evaluate()
        self.assertEqual(result["alignment"]["fixedPairs"], 0)
        self.assertEqual(result["alignment"]["ambiguousPairs"], 2)
        self.assertIsNone(result["groups"]["heldOut"]["systems"]["initial"]["single"]["errorAmongResolved"])
        for sample in self.draft["samples"][:2]:
            sample["spans"] = [span(0, 1000, unknown=True)]
        self.assertEqual(self.evaluate()["alignment"]["votedMs"], 0)

    def test_fail_closed(self):
        for mutation in ({"reference": [1, 3]}, {"heldOut": [3, 4]}, {"challenge": [5, 8, 9, 9]},
                         {"reference": [True, 2]}, {"reference": [], "heldOut": [1, 2, 3, 4, 6, 7]}):
            with self.assertRaises(ValueError):
                score.assess(self.src, self.plan, self.draft, dict(self.split, **mutation))
        bad = deepcopy(self.draft)
        bad["samples"][7]["uncovered"] = []
        with self.assertRaises(ValueError):
            score.assess(self.src, self.plan, bad, self.split)
        with self.assertRaises(ValueError):
            score.assess(self.src, self.plan, self.draft, self.split, min_confidence=float("nan"))
        self.lines[2]["signature"] = "invalid"
        self.write_checks()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.rows[3]["revision"] = 1
        self.write_snapshot()
        with self.assertRaises(ValueError):
            score.assess(self.src, self.plan, self.draft, self.split)

    def test_overlap_leakage(self):
        original = deepcopy(self.rows)
        for key in ("offsetMs", "partOffsetMs"):
            self.rows = deepcopy(original)
            self.rows[2][key] = self.rows[1][key] + 999
            self.write_snapshot()
            with self.assertRaises(ValueError):
                score.assess(self.src, self.plan, self.make_export(), self.split)

    def test_solvers_agree(self):
        rng = random.Random(15)
        for n, m in ((1, 4), (2, 1), (4, 4), (3, 5), (4, 0)):
            for _ in range(10):
                weights = [[rng.randrange(8) for _ in range(m)] for _ in range(n)]
                expected = max(sum(weights[i][j] for i, j in enumerate(order) if j < m)
                               for order in itertools.permutations(range(m+n), n))
                self.assertEqual(score._optimum(weights)[0], expected)

    def test_private_cli(self):
        files = []
        for name, data in (("plan", self.plan), ("draft", self.draft), ("split", self.split)):
            source = self.root / (name+".json")
            source.write_text(json.dumps(data))
            files.append(source)
        report = self.root / "report.json"
        cmd = [sys.executable, "-B", "portable/assessment.py", self.src, *files, report, "--voice-map", self.checks]
        result = subprocess.run(cmd, capture_output=True, check=True)
        self.assertEqual((result.stdout, result.stderr), (b"", b""))
        contents = report.read_text()
        self.assertEqual(json.loads(contents), self.evaluate())
        for forbidden in (SECRET, "V01", self.draft["setSignature"], "a"*64):
            self.assertNotIn(forbidden, contents)
        self.assertEqual(report.stat().st_mode & 0o077, 0)
        failure = subprocess.run(cmd, capture_output=True)
        self.assertNotEqual(failure.returncode, 0)
        self.assertNotIn(str(self.root).encode(), failure.stderr)
        self.assertEqual(report.read_text(), contents)
        with self.assertRaises(ValueError):
            score.build(self.src, *files, files[0], force=True)
        report_data = score.assess(self.src, self.plan, self.draft, self.split)
        self.assertEqual(list(report_data["groups"]["heldOut"]["systems"]), ["initial"])


if __name__ == "__main__":
    unittest.main()
