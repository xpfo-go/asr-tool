import unittest

from lab.experiments.meetings.word_assignment import dominant, diagnostic


class AssignmentProbeTests(unittest.TestCase):
    def test_vote_retains_ties_and_concurrent_speech_as_unassigned(self):
        turns = [dict(start=0, end=.4, speaker="a", confidence=1),
                 dict(start=.4, end=.8, speaker="b", confidence=1),
                 dict(start=.7, end=1, speaker="a", confidence=1)]
        self.assertEqual(list(dominant([(0, 800, "a")], turns[:2]))[0][3:], (None, False))
        self.assertEqual(list(dominant([(600, 900, "b")], turns))[0][3:], (None, True))
        self.assertEqual(list(dominant([(100, 600, "c")], turns))[0][3:], ("a", False))

    def test_unknown_reference_and_overlap_deletions(self):
        ref = dict(text="甲乙丙丁", words=[dict(start=0, end=1, speaker="a", text="甲乙"),
                                         dict(start=.5, end=1, speaker="b", text="丙"),
                                         dict(start=1, end=2, speaker=None, text="丁")])
        rows = [dict(id=0, start_ms=0, end_ms=2000, text="甲丙丁", speaker="one")]
        result = diagnostic(ref, rows, {"one": "a"})
        self.assertEqual((result["mixed"], result["overlapping_deletions"]), (1, 1))
        self.assertEqual((result["correct"], result["short_wrong"]), (1, 1))
