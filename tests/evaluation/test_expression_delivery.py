import unittest

from lab.experiments.dictation.expression_delivery import inspect, spans


class ExpressionDeliveryTests(unittest.TestCase):
    def test_cross_endpoint_word_only_when_display_joins_it(self):
        rows = [dict(type="final", text="work", utterance_id=1, received_samples=8000),
                dict(type="final", text="flow", utterance_id=2, received_samples=32000)]
        self.assertEqual(inspect(rows, False)["endpoint"]["latin"]["total"], 2)
        rows[1]["join_previous"] = True
        self.assertEqual(inspect(rows, False)["endpoint"]["latin"],
                         {"total": 1, "split": 1, "at_least_1s": 1})

    def test_no_double_counting_and_no_merging_across_words(self):
        self.assertEqual(list(spans("付1,500.25万元，不要 go now")),
                         [("quantity", 1, 9), ("negation", 9, 11),
                          ("latin", 11, 13), ("latin", 13, 16)])

    def test_append_only_can_still_split_amount_and_negation(self):
        def event(kind, text, time):
            return dict(type=kind, text=text, emitted_seconds=time, utterance_id=1)
        rows = [event("provisional", "付15", 1), event("provisional", "付150元，不", 2),
                event("provisional", "付150元，不要。", 2.5), event("final", "付150元，不要。", 4)]
        report = inspect(rows, True)
        self.assertEqual(report["immediate"]["quantity"]["at_least_1s"], 1)
        self.assertEqual(report["immediate"]["negation"]["split"], 1)
        self.assertEqual(report["clause"]["quantity"]["split"], 0)
        self.assertEqual(report["hold_tail"]["quantity"]["split"], 0)
        self.assertEqual(report["hold_tail"]["negation"]["split"], 0)
        self.assertEqual(report["endpoint"]["negation"]["split"], 0)
        rows[-1]["text"] = "付15元，不要。"
        with self.assertRaises(ValueError):
            inspect(rows, True)
