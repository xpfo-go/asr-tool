import unittest

from lab.experiments.dictation.live_sections import complete_units, deadline_stages, sections, source_names, turn


class LiveSectionsTests(unittest.TestCase):
    def test_deadline_includes_lookahead_but_ignores_audio_read_after_cut(self):
        units = [dict(start=i, end=i + 1) for i in range(0, 60, 10)]
        events = []
        for i, (end, received, notified, published) in enumerate([
                (3, 3, 3, 3), (3.1, 3.2, 3.3, 3.4), (3, 3.2, 3.3, 3.4),
                (3, 3, 3.3, 3.4), (3, 3, 3, 3.4), (3, 3, 3, 3)]):
            t = 10 * i
            common = dict(utterance_id=i + 1, start=t, end=t + end, text="" if i == 5 else "好")
            events.append(dict(common, type="provisional", reason="endpoint",
                               received_samples=round((t + received) * 16000), emitted_seconds=t + notified))
            events.append(dict(common, type="final", received_samples=round((t + published) * 16000),
                               emitted_seconds=t + published))
        self.assertEqual(deadline_stages(units, events),
                         dict(timely=1, missing=1, boundary=1, input=1, notification=1, publication=1))

    def test_strict_match_charges_insertions_and_keeps_empty_units(self):
        units = [dict(start=0, end=1, text="甲乙"), dict(start=1, end=2, text="丙丁"),
                 dict(start=2, end=3, text="[*]")]
        def measure(text):
            event = dict(start=0, end=2, text=text, utterance_id=1)
            events = [dict(event, type="provisional", emitted_seconds=2),
                      dict(event, type="final", emitted_seconds=5)]
            return complete_units(units, events, paced=True)
        result = measure("甲乙多丙丁")
        self.assertEqual(result["counts"]["units"], 3)
        self.assertEqual(result["counts"]["empty"], 1)
        self.assertEqual(result["counts"]["gained"], 1)
        self.assertEqual(result["timely"]["immediate"], 1)
        self.assertEqual(result["timely"]["endpoint"], 0)
        self.assertEqual(measure("多甲乙丙丁多")["counts"]["clean"], 0)

    def test_keeps_uncovered_and_deleted_units_and_resets_at_source_boundary(self):
        ref = dict(duration=6, id="all",
                   sources=[dict(id="a", start_sample=0), dict(id="b", start_sample=48000)],
                   words=[dict(start=0, end=1, text="不交款", speaker="甲"),
                          dict(start=1, end=2, text="收款", speaker="乙"),
                          dict(start=3, end=4, text="API3", speaker="甲")])
        events = [dict(type="final", utterance_id=1, start=1, end=2, text="收款", emitted_seconds=4),
                  dict(type="final", utterance_id=2, start=3, end=4, text="API5呀", emitted_seconds=7)]
        result = sections(ref, events)
        counts = result["all"]["counts"]
        self.assertEqual(counts["fully_deleted"], 1)
        self.assertEqual(counts["negation_wrong"], 1)
        self.assertEqual(counts["number_wrong"], 1)
        self.assertEqual(counts["latin"], 3)
        self.assertEqual(counts["errors"], 5)
        self.assertEqual(result["source/b"]["counts"]["errors"], 2)
        self.assertEqual(result["turn/switch"]["final"]["missing"], 1)
        self.assertEqual(result["turn/last"]["final"]["total"], 2)
        self.assertEqual(result["all"]["final"]["timely"], 1)
        self.assertEqual(result["all"]["first"]["missing"], 3)
        with self.assertRaises(ValueError):
            sections(ref, events + [events[-1]])
        ref["sources"][1]["start_sample"] = 24000
        with self.assertRaises(ValueError):
            list(source_names(ref))

    def test_unknown_speaker_is_not_a_switch(self):
        self.assertEqual(turn(dict(end=1), dict(start=1)), "unknown")
        self.assertEqual(turn(dict(end=2), dict(start=1)), "overlap")

    def test_unpaced_uses_cut_samples_and_preserves_sound_label_errors(self):
        ref = dict(duration=6, id="a", words=[dict(start=0, end=1, text="好的", speaker="甲"),
                                            dict(start=1, end=2, text="[LAUGHTER]")])
        event = dict(utterance_id=1, start=0, end=3, text="好的", emitted_seconds=.1)
        events = [dict(event, type="provisional", end=.8, received_samples=16000),
                  dict(event, type="provisional", reason="endpoint", received_samples=56000),
                  dict(event, type="final", received_samples=96000)]
        groups = sections(ref, events, paced=False)
        self.assertNotIn("final", groups["all"])
        self.assertEqual(groups["all"]["cut"]["timely"], 1)
        self.assertEqual(groups["length/1-4/turn/unknown"]["cut"]["maximum"], 2.5)
        self.assertEqual(groups["all"]["counts"]["errors"], 8)
        self.assertEqual(groups["all"]["counts"]["sound_labels_deleted"], 1)
