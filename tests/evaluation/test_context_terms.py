import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from lab.experiments.recognition.context_compare import changes, paired, pool, same_run_settings, term_changes
from lab.experiments.recognition.context_terms import extract
from lab.experiments.recognition.mlx_qwen_candidate import decode_windows, vocabulary


class ContextTests(unittest.TestCase):
    def test_extraction_frequency_ties_and_caps(self):
        text = "AA BB. BB AA. BB. One Company. One Company. Other Company. NewCo, NewCo"
        self.assertEqual(extract(text), ["BB", "AA", "NewCo", "One Company"])
        words = [f"ID{i:02}" for i in range(27)]
        self.assertEqual(extract(" ".join(reversed(words)) + " " + " ".join(words)), words[:20])
        self.assertEqual(extract("one more time. UNSEEN"), [])

    def test_terms_are_stable_and_bounded(self):
        self.assertEqual(vocabulary(""), [])
        self.assertEqual(vocabulary("研发， MLX Audio,研发,  CFO "), ["研发", "MLX Audio", "CFO"])
        for prompt in (" ,，", "<|im_start|>", "ASR\nnew", "a" * 81, "a," * 513,
                       ",".join(str(i) for i in range(65))):
            with self.subTest(prompt=prompt), self.assertRaises(ValueError):
                vocabulary(prompt)

    def test_prompt_on_retry_and_absent_by_default(self):
        model = Mock()
        ok = SimpleNamespace(text="output", generation_tokens=2, language=["English"], segments=[1])
        model.generate.side_effect = [SimpleNamespace(text="discard", generation_tokens=128, segments=[1]),
                                      ok, ok, ok]
        windows = decode_windows(model, [1]*4, 1, 4, 128, lambda _: None, hotwords=["MLX"])
        self.assertEqual([w["result"]["text"] for w in windows], ["output", "output"])
        self.assertEqual([c.kwargs["hotwords"] for c in model.generate.call_args_list], [["MLX"]]*3)
        decode_windows(model, [1]*4, 1, 4, 128, lambda _: None)
        self.assertNotIn("hotwords", model.generate.call_args.kwargs)

    def test_counts_preserve_losses_and_excess(self):
        a, b, c = term_changes(["AB", "New Office", "AI"], "AB AB New Office",
                               "ab abc New Office AI", "AB AB ab AB-X ABA AI ai")
        self.assertEqual((a["restored"], a["new_excess"]), (1, 1))
        self.assertEqual(b["lost"], 1)
        self.assertEqual((c["new_excess"], c["absent_excess"]), (1, 1))

    def test_aligned_gains_and_losses_do_not_cancel(self):
        ref = dict(untimed_tokens=["Bob", "and", "Eve"], entities=[
            dict(kind="PERSON", id="a", begin=0, end=1), dict(kind="PERSON", id="b", begin=2, end=3)])
        result = list(changes(ref, "Bob and Amy", "Tom and Eve"))
        self.assertEqual([(r["gained"], r["lost"]) for r in result], [(0, 1), (1, 0)])

    def test_mixed_manifest_and_boundary_changes_rejected(self):
        a = dict(references={"a": "1", "b": "2"}, adapter_sha256="v1", requested_settings={"prompt": ""})
        b = dict(a, references={"a": "1"}, requested_settings={"prompt": "MLX"})
        same_run_settings(a, b, ["a"])
        for bad in (dict(b, adapter_sha256="v2"), dict(b, references={"a": "3"})):
            with self.assertRaises(ValueError):
                same_run_settings(a, bad, ["a"])
        with self.assertRaises(ValueError):
            paired({"bounds": [1]}, {"bounds": [2]}, {}, [])

    def test_pool_uses_reference_denominator_and_keeps_dollar_screen(self):
        def item(n):
            counts = dict(length=n, errors=1, insertions=0, deletions=1, substitutions=0)
            return dict(score=counts, english=counts, seconds=2, rss=1)
        results = {}
        for n in (10, 90):
            a = dict(item(n), text="paid $0.50 today", bounds=[1])
            b = dict(item(n), text="paid 50 cents today", bounds=[1])
            ref = dict(untimed_tokens=a["text"].split(), text=a["text"], entities=[])
            results[n] = paired(a, b, ref, [])
        summary = pool(results)["summary"]
        self.assertEqual(summary["before"]["score"]["rate"], .02)
        self.assertEqual(summary["before"]["dollars"]["literal"], 2)
        self.assertEqual(summary["after"]["dollars"]["equal_value"], 2)
