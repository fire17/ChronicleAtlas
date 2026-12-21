import io
import unittest

from speech.live import intervals, read_blocks, records


class Probe:
    def __init__(self):
        self.n = 0
        self.previous_evidence = []

    def push(self, samples):
        self.n += 1
        if self.n == 1:
            return [(300, 1000, "unknown")]
        self.previous_evidence = [(100, 1000, "S001")]
        return [(1000, 1200, "S001"), (1100, 1500, "unknown")]


class LiveOutputTests(unittest.TestCase):
    def test_one_revision_immutable_evidence_and_tail(self):
        steps = iter(records(Probe(), [bytes(16000), bytes(8000)], "example"))
        first = next(steps)
        self.assertFalse(first["final"])
        second, third, last = steps
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(first["intervals"][0]["speakers"], ["unknown"])
        self.assertEqual(second["intervals"][0]["speakers"], ["S001"])
        self.assertTrue(second["changed"])
        self.assertEqual(last["id"], third["id"])
        self.assertTrue(last["final"])
        self.assertFalse(last["verified"])
        self.assertEqual(last["end_ms"], 1500)
        self.assertTrue(last["intervals"][1]["overlap"])

    def test_unchanged_last_block_and_empty_stream(self):
        row, = records(Probe(), [bytes(16000)], "example", final_only=True)
        self.assertTrue(row["final"])
        self.assertFalse(row["changed"])
        self.assertEqual(list(records(Probe(), [], "example")), [])
        self.assertEqual(list(intervals([])), [])

    def test_pipe_packetization_and_broken_sample(self):
        class Partial(io.BytesIO):
            def read(self, size=-1):
                return super().read(min(3, size))
        self.assertEqual(list(read_blocks(Partial(b"0123456789"), 4)), [b"01234567", b"89"])
        with self.assertRaises(ValueError):
            list(read_blocks(Partial(b"123"), 4))
