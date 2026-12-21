import unittest

from speech.meetings import simultaneous


class MeetingTests(unittest.TestCase):
    def test_overlap_keeps_equal_unknown_slots_separate(self):
        rows = [(0, 200, "A"), (80, 300, "A"), (100, 400, "B"),
                (500, 600, "unknown"), (540, 700, "unknown")]
        self.assertEqual(simultaneous(rows), [(100, 300), (540, 600)])

    def test_overlap_across_speaker_change_is_one_event(self):
        self.assertEqual(simultaneous([(1, 200, "A"), (50, 80, "B"), (80, 150, "C")]),
                         [(50, 150)])
