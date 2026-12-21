import unittest

from lab.experiments.dictation.stable_delivery import alignment, delivery, propose, score


class StableDeliveryTests(unittest.TestCase):
    def test_number_and_punctuation(self):
        self.assertEqual(propose("", "预算1,500.25万元，稍后", "clause"), "预算1,500.25万元，")
        self.assertEqual(propose("", "预计3.", "sentence"), "")
        self.assertEqual(propose("还没付", "还没付款", "agreement"), "还没付")

    def test_retraction_then_restore_and_out_of_order_final(self):
        def event(i, kind, text, wall):
            return dict(type=kind, utterance_id=i, text=text, emitted_seconds=wall, received_samples=16000)
        rows = [event(1, "provisional", "不行。", 1), event(1, "provisional", "行。", 2),
                event(2, "final", "好", 3), event(1, "final", "不行。", 4)]
        _, times, stats = delivery(rows, "sentence", True)
        self.assertEqual(stats["conflicts"], 1)
        self.assertEqual(times, [4, 4, 3])
        self.assertEqual(delivery(rows, "endpoint", False)[1], [1, 1, 1])

    def test_early_missing_and_inserted_text_do_not_pass(self):
        units = [dict(start=1, end=2, text="甲乙"), dict(start=3, end=4, text="丙丁")]
        mapping = list(alignment(units, [dict(start=0, end=5, text="甲多乙丙")]))
        result = score(units, mapping, [.9, 1, 1.1, 4])
        self.assertEqual(result["matched_2s"], 2)
        self.assertEqual(result["opening_eligible"], 2)
        self.assertEqual(result["reference"], 4)
        self.assertEqual(result["opening_1s"], 0)
        self.assertEqual(result["exact_unit_2s"], 0)
