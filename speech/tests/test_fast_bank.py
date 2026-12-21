import unittest

from speech.fast_bank import FrameBank


class FastBankTests(unittest.TestCase):
    def test_no_labels_without_anchor_and_no_learning_silence(self):
        bank = FrameBank(dimension=2)
        for _ in range(20):
            bank.push([1, 0], False)
        for _ in range(4):
            bank.push([0, 1], True)
        result = list(bank.finish())
        self.assertEqual(result[-1], (23, "unknown"))
        self.assertFalse(bank.profiles)
        self.assertFalse(bank.queue)

    def test_bounded_and_stable_with_returning_voices(self):
        bank = FrameBank(dimension=2, capacity=2)
        all_labels = []
        for block in range(20):
            for _ in range(40):
                step = bank.push([1, 0] if block%2 == 0 else [0, 1], True)
                if step:
                    all_labels.append(step)
                self.assertLessEqual(len(bank.queue), 12)
                self.assertLessEqual(bank.vector_bytes, (12+2)*2*4)
        all_labels.extend(bank.finish())
        self.assertEqual(len(all_labels), 800)
        self.assertEqual(len(bank.profiles), 2)
        self.assertEqual(all_labels[641], (641, "S001"))
        self.assertEqual(all_labels[691], (691, "S002"))

    def test_full_gallery_never_forces_new_voice(self):
        bank = FrameBank(dimension=2, capacity=1)
        for _ in range(18):
            bank.push([1, 0], True)
        for _ in range(18):
            bank.push([0, 1], True)
        self.assertEqual(list(bank.finish())[-1][1], "unknown")
        self.assertEqual(len(bank.profiles), 1)
