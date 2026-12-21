import unittest

from lab.experiments.recognition.mixed_clip_probe import score_report


class MixedClipProbeTests(unittest.TestCase):
    def test_paired_scores_are_weighted_and_keep_clip_identity(self):
        manifest = dict(source_sha256="source", clips=[dict(id="clip-1", text="hello 世界")])
        report = dict(source_sha256="source", results=[dict(id="clip-1", modes=[
            dict(language="auto", text="hello 世界"),
            dict(language="Chinese", text="哈喽 世界")])])
        totals = score_report(manifest, report)
        self.assertEqual(totals["auto"]["character"], dict(errors=0, length=7, rate=0))
        # jiwer aligns the full character sequence after removing spaces.
        # Replacing the five-letter English token with two Han characters
        # therefore scores three deletions and two substitutions.
        self.assertEqual(totals["Chinese"]["character"]["errors"], 5)
        self.assertEqual(report["results"][0]["modes"][1]["english"]["length"], 1)
        self.assertEqual(totals["auto"]["worst_clip"][1], "clip-1")

    def test_score_rejects_wrong_replay_identity(self):
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            score_report(dict(source_sha256="source", clips=[]),
                         dict(source_sha256="wrong", results=[]))


if __name__ == "__main__":
    unittest.main()
