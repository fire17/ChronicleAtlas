import unittest

from speech.audit import audit_rows


def row(model, parts):
    return dict(id=model, model=model, text="".join(p[1] for p in parts), verified=False,
                start_ms=parts[0][0], end_ms=parts[-1][0]+200, alignment="word",
                words=[dict(start_ms=t, end_ms=t+200, text=w, probability=.95)
                       for t, w in parts])


def labels(item):
    return [w["lexical_evidence"]["status"] for w in item["words"]]


class AuditTests(unittest.TestCase):
    def test_preserve_right_to_left_text_and_disagreements(self):
        a = row("small", [(20, " שָלוֹם!"), (400, " עולם")])
        b = row("large", [(40, " שלום"), (450, " אחר")])
        output = list(audit_rows([a], [b]))[0]
        self.assertEqual(output["text"], " שָלוֹם! עולם")
        self.assertFalse(output["verified"])
        self.assertEqual(labels(output), ["supported", "disagreement"])
        self.assertTrue(output["words"][1]["review"])

    def test_no_double_credit_within_and_between_buffers(self):
        a = row("small", [(19200, " repeat"), (19700, " repeat")])
        b = row("small", [(20010, " repeat")])
        c = row("large", [(19720, " Repeat.")])
        left, right = audit_rows([a, b], [c])
        self.assertEqual(labels(left), ["disagreement", "supported"])
        self.assertEqual(labels(right), ["missing"])

    def test_confidence_overlap_or_same_decoder_cannot_corroborate(self):
        for issue in ("probability", "overlap_ms", "duplicate"):
            a = row("small", [(50, "word")])
            b = row("small" if issue == "duplicate" else "large", [(50, "word")])
            b["words"][0][issue] = .3
            output = next(audit_rows([a], [b]))
            self.assertNotEqual(labels(output), ["supported"])
            self.assertIn("lexical_review", output["review_reasons"])
