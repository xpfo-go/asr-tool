import itertools
import unittest

from rapidfuzz.distance import Levenshtein
from lab.experiments.meetings.segment_oracle import compare, minimum_errors


class SegmentOracleTest(unittest.TestCase):
    def test_oracle_matches_exhaustive_paths_including_empty_outputs(self):
        choices = [("第一", "第"), ("", "一", "二"), ("天见", "天", "天见"), ("", "面")]
        for ref in ("第一天见面", "第二天", "面", "第天", "", "再见"):
            expected = min(Levenshtein.distance(ref, "".join(path)) for path in itertools.product(*choices))
            self.assertEqual(minimum_errors(ref, choices), expected)

    def test_cannot_switch_inside_one_final(self):
        self.assertEqual(minimum_errors("甲乙", [("甲丙", "丁乙")]), 1)
        self.assertEqual(minimum_errors("甲乙", [("甲", "丁"), ("丙", "乙")]), 0)
        with self.assertRaises(ValueError):
            minimum_errors("甲", [()])

    def test_length_control_uses_normalized_characters_and_fixed_ties(self):
        result = compare("甲乙丙", ["甲。", "乙丙"], ["好", "乙"])
        self.assertEqual(result["longer_small_tie"], 0)
        self.assertEqual(result["longer_large_tie"], 1)
        self.assertEqual(result["oracle"], 0)
        with self.assertRaises(ValueError):
            compare("甲", [""], [])
