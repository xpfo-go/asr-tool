import unittest

from lab.benchmarks.live_evaluate import score_live


class EndpointAblationTest(unittest.TestCase):
    def test_paired_deadlines_keep_missing_text_and_separate_gains_from_losses(self):
        from lab.experiments.dictation.endpoint_ablation import deadline_flags, paired_deadlines
        units = [dict(start=a, end=b) for a, b in [(0, 1), (.9, 2), (2.8, 3), (4.6, 5)]]
        cut = dict(type="provisional", reason="endpoint", text="一", start=0, end=2, received_samples=48000)
        empty = dict(cut, start=2, end=3, text="")
        before = list(deadline_flags(units, [cut, empty]))
        self.assertEqual(before, [("under_800ms", True), ("800_to_1599ms", True),
                                  ("at_least_1600ms", False), ("last", False)])
        after = deadline_flags(units, [dict(cut, received_samples=48001), dict(empty, text="二")])
        groups = paired_deadlines(before, after)
        self.assertEqual(groups["under_800ms"]["lost"], 1)
        self.assertEqual(groups["at_least_1600ms"]["gained"], 1)
        self.assertEqual(groups["last"]["total"], 1)
        with self.assertRaises(ValueError):
            paired_deadlines(before, before[:-1])

    def test_direct_pair_changes_only_silence(self):
        from lab.experiments.dictation.endpoint_ablation import verify_pair
        base = dict(review="none", review_models={}, references={"a": "ref"}, network_denied=True,
                    endpoint_ms=1600, binary_sha256="original", paced=False)
        trial = dict(base, endpoint_ms=800)
        verify_pair(base, trial)
        for change in [dict(review="whisper"), dict(paced=True), dict(endpoint_ms=1600),
                       dict(references={"a": "different"}), dict(binary_sha256="different")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_pair(base, dict(trial, **change))

    def test_sentence_pair_requires_continuous_x_asr_and_same_silence(self):
        from lab.experiments.dictation.endpoint_ablation import verify_pair
        base = dict(review="none", references={"a": "ref"}, network_denied=True, stream="x-asr",
                    continuous=True, sentence_endpoints=False, endpoint_ms=1600)
        trial = dict(base, sentence_endpoints=True)
        verify_pair(base, trial)
        with self.assertRaises(ValueError):
            verify_pair(base, dict(trial, endpoint_ms=800))
        for changed in [dict(continuous=False), dict(stream="zipformer")]:
            with self.assertRaises(ValueError):
                verify_pair(dict(base, **changed), dict(trial, **changed))

    def test_visible_line_count_ignores_empty_events_but_never_joins_across_them(self):
        from lab.experiments.dictation.endpoint_ablation import display_lines
        events = [dict(utterance_id=i, text=t, join_previous=True)
                  for i, t in enumerate(("audio", "book", "", "note", "s"), 1)]
        self.assertEqual(display_lines(reversed(events)), ["audiobook", "notes"])


class LiveTimingTest(unittest.TestCase):
    def setUp(self):
        self.ref = dict(id="sample", domain="test", duration=3, text="first second", text_timing="utterance",
                        words=[dict(start=.5, end=1.5, text="first"), dict(start=1.5, end=2.5, text="second")])
        self.events = [dict(type="run_start", sample_rate=16000, duration=3, paced=True)]
        for revision, kind, end, reason in [(1, "provisional", 1, "streaming"),
                                             (2, "provisional", 2, "endpoint"), (3, "final", 2, "done")]:
            self.events.append(dict(type=kind, utterance_id=1, revision=revision, start=.5, end=end,
                                    text="first", reviewed=False, reason=reason,
                                    emitted_seconds=end + .1, received_samples=end * 16000))
        self.events.append(dict(type="run_end", received_samples=48000, pending_review_samples=0,
                                peak_review_samples=24000, elapsed_seconds=3.1))

    def test_direct_mode_rejects_review_or_different_threshold(self):
        from lab.benchmarks.live_evaluate import validate_mode
        events = [dict(e) for e in self.events]
        events[0].update(model="x-asr", continuous=True, review="none", endpoint_silence_seconds=.8,
                         review_model_load_seconds=0)
        events[3]["reason"] = "streaming_final"
        validate_mode(events, "x-asr", True, False, "none", 800)
        with self.assertRaises(ValueError):
            validate_mode(events, "x-asr", True, False, "none", 800, sentence_endpoints=True)
        events[0]["sentence_endpoints"] = True
        validate_mode(events, "x-asr", True, False, "none", 800, sentence_endpoints=True)
        events[0].pop("sentence_endpoints")
        with self.assertRaises(ValueError):
            validate_mode(events, "x-asr", True, False, "none", 1600)
        events[3]["reviewed"] = True
        with self.assertRaises(ValueError):
            validate_mode(events, "x-asr", True, False, "none", 800)

    def test_unpaced_input_wait_uses_lookahead_and_counts_missing_outputs(self):
        events = [dict(e) for e in self.events]
        events[0]["paced"] = False
        for event in events[2:4]:
            event.update(received_samples=48000, emitted_seconds=3.1)
        report = score_live(self.ref, events, pcm=[0] * 48000)
        self.assertEqual(report["input_wait_p95_seconds"], 1.5)
        self.assertIsNone(report["utterance_end_to_final_p95_seconds"])
        self.assertEqual(report["cuts_within_2s"], 2)
        for event in events[1:4]:
            event["text"] = ""
        report = score_live(self.ref, events, pcm=[0] * 48000)
        self.assertEqual(report["reference_units"], 2)
        self.assertEqual(report["ends_without_text"], 2)
        self.assertEqual(report["cuts_within_2s"], 0)

    def test_deadline_partitions_endpoint_and_post_cut_waits(self):
        ref = dict(self.ref, words=[dict(start=.5, end=.6, text="first"),
                                    dict(start=.7, end=1, text="second")])
        events = [dict(e) for e in self.events]
        events[-3].update(end=3, received_samples=48000, emitted_seconds=3.1)
        events[-2].update(end=3, received_samples=48000)
        events[-2]["emitted_seconds"] = 3.2
        events[-1]["elapsed_seconds"] = 3.2
        row = score_live(ref, events, pcm=[0] * 48000)
        self.assertEqual(row["ends_late_by_cut"], 1)
        self.assertEqual(row["ends_late_after_cut"], 1)
        self.assertAlmostEqual(row["endpoint_wait_p95_seconds"], 2.4)
        self.assertAlmostEqual(row["post_cut_wait_p95_seconds"], .2)
        events[0]["paced"] = False
        self.assertIsNone(score_live(ref, events, pcm=[0] * 48000)["ends_late_after_cut"])

    def test_silence_requires_pcm_evidence(self):
        for pcm in (None, [1] * 48000, [0] * 47999 + [1]):
            with self.assertRaisesRegex(ValueError, "ownership"):
                score_live(self.ref, self.events, pcm=pcm)

    def test_repeated_endpoint_does_not_count_as_second_onset(self):
        report = score_live(self.ref, self.events, pcm=[0] * 8000 + [1] * 24000 + [0] * 16000)
        self.assertEqual(report["onsets_without_output"], 1)
        self.assertEqual(report["onsets_with_change_within_1s_fraction"], .5)

    def test_final_delay_includes_endpoint_wait(self):
        self.events[3]["emitted_seconds"] = 3.6
        self.events[-1]["elapsed_seconds"] = 3.7
        pcm = [0] * 8000 + [1] * 24000 + [0] * 16000
        report = score_live(self.ref, self.events, pcm=pcm)
        self.assertAlmostEqual(report["utterance_end_to_final_p95_seconds"], 2.1)
        self.assertAlmostEqual(report["finalization_p95_seconds"], 1.5)
        self.assertEqual(report["ends_with_final_within_2s_fraction"], .5)
        self.assertAlmostEqual(report["drain_seconds"], .7)
        self.events[0]["paced"] = False
        report = score_live(self.ref, self.events, pcm=pcm)
        self.assertIsNone(report["utterance_end_to_final_p95_seconds"])
        self.assertIsNone(report["drain_seconds"])

    def test_adjacent_onsets_do_not_share_one_change(self):
        self.events[1]["end"] = 1.5
        self.events[1]["emitted_seconds"] = 1.6
        self.events[1]["received_samples"] = 24000
        report = score_live(self.ref, self.events, pcm=[0] * 48000)
        self.assertEqual(report["onsets_with_output"], 1)


class PrefixScheduleTests(unittest.TestCase):
    def test_only_digital_zeroes_can_be_skipped(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        self.assertEqual(list(schedule([0] * FRAME * 10)), [])
        self.assertEqual(list(schedule([.0001] * FRAME)), [(0, FRAME, True)])

    def test_trailing_zero_does_not_discard_pending_weak_audio(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        samples = [0] * FRAME + [.0001] * FRAME + [0] * FRAME
        self.assertEqual(list(schedule(samples)), [(FRAME, 3 * FRAME, True)])

    def test_prefix_and_endpoint_own_the_same_audio(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        waveform = [0] * FRAME + [1] * (6 * FRAME) + [0] * (9 * FRAME) + [1] * 3
        self.assertEqual(list(schedule(waveform)), [(FRAME, FRAME * 7, False),
                                                    (FRAME, FRAME * 15, True),
                                                    (16 * FRAME, len(waveform), True)])

    def test_text_change_does_not_establish_matching_prefix(self):
        from lab.metrics.score_prefix import prefix_screen
        units = [dict(start=1, end=3, text="嗯，我觉得"), dict(start=4, end=5, text="um hello")]
        first = dict(type="provisional", text="嗯。", utterance_id=1, start=.96,
                     end=1.44, emitted_seconds=1.55)
        result = prefix_screen(units, [first, dict(first, text="我觉", end=2, emitted_seconds=2.2),
                                       dict(first, utterance_id=2, start=4, text="Hello", end=4.5,
                                            emitted_seconds=4.7)])
        self.assertEqual(result["eligible"], 2)
        self.assertEqual(result["matched"], 2)
        self.assertEqual(result["within_1s"], 1)

    def test_prefix_retraction_and_late_restart_do_not_count_as_stable(self):
        from lab.metrics.score_prefix import prefix_screen
        units = [dict(start=1, end=3, text="Hello")]
        first = dict(type="provisional", text="Hello", utterance_id=1,
                     start=.96, end=1.44, emitted_seconds=1.6)
        wrong = dict(first, text="yellow", end=1.8, emitted_seconds=1.9)
        final = dict(first, type="final", end=3, emitted_seconds=3.1)
        result = prefix_screen(units, [first, wrong, final])
        self.assertEqual(result["within_1s"], 1)
        self.assertEqual(result["visible_at_1s"], 0)
        self.assertEqual(result["stable_within_1s"], 0)
        result = prefix_screen(units, [first, final])
        self.assertEqual(result["stable_within_1s"], 1)
        restarted = [dict(e, start=1.3) for e in (first, final)]
        self.assertEqual(prefix_screen(units, restarted)["stable_within_1s"], 0)

    def test_initial_wait_only_changes_first_update(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        samples = [1] * (FRAME * 20)
        self.assertEqual(list(schedule(samples, first_frames=10)),
                         [(0, 10 * FRAME, False), (0, 16 * FRAME, False), (0, 20 * FRAME, True)])
        self.assertEqual(list(schedule(samples[:FRAME], first_frames=10)), [(0, FRAME, True)])

    def test_failed_prefix_preserves_previous_and_final_redecodes_all_audio(self):
        from unittest.mock import patch
        from lab.experiments.dictation.mlx_live_probe import replay, FRAME, IncompleteGeneration
        from types import SimpleNamespace
        import numpy as np
        calls = []

        class Decoder:
            def generate(self, pcm, max_tokens, **kwargs):
                calls.append(len(pcm))
                return SimpleNamespace(text="ok", segments=[{}], language=["English"],
                                       generation_tokens=max_tokens if len(calls) == 2 else 1)

        events = []
        with patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Decoder(), np.ones(13 * FRAME), lambda _: None, events.append)
        self.assertEqual(calls, [6 * FRAME, 12 * FRAME, 13 * FRAME])
        self.assertEqual([e["type"] for e in events], ["run_start", "provisional",
                                                      "provisional", "final", "run_end"])
        self.assertEqual(events[-1]["skipped_prefixes"][0]["end_sample"], FRAME * 12)
        self.assertEqual(events[-2]["received_samples"], FRAME * 13)
        calls.clear()
        events.clear()
        with patch("lab.experiments.dictation.mlx_live_probe.time.sleep"), self.assertRaises(IncompleteGeneration):
            replay(Decoder(), np.ones(12 * FRAME), lambda _: None, events.append)
        self.assertEqual([e["type"] for e in events], ["run_start", "provisional"])

    def test_withdrawals_ignore_punctuation_and_utterance_boundaries(self):
        from lab.metrics.score_prefix import revisions
        rows = [dict(type=kind, utterance_id=key, text=text) for key, kind, text in [
            (1, "provisional", "ABC!"), (1, "provisional", "ab cd"),
            (1, "provisional", "abX"), (1, "final", "abx"),
            (2, "provisional", "乙"), (2, "final", "甲")]]
        self.assertEqual(revisions(rows), dict(withdrawn=3, final_characters=4, changes=5,
                                              withdrawn_per_final_character=.75))


class DisplayTest(unittest.TestCase):
    def test_timer_releases_stale_preview_and_never_overwrites_a_final(self):
        from lab.experiments.dictation.live_display import display_events, compare_display
        first = dict(type="provisional", utterance_id=1, text="hello", emitted_seconds=.4)
        second = dict(first, text="你好", emitted_seconds=.8)
        final = dict(second, type="final", emitted_seconds=2.)
        rows = [first, second, final]
        shown = list(display_events(rows, policy="bounded"))
        self.assertAlmostEqual(shown[1]["emitted_seconds"], 1.35)
        self.assertEqual(shown[-1], final)
        self.assertAlmostEqual(compare_display(rows, policy="bounded")["delay_max"], .55)
        early = dict(final, emitted_seconds=1.1)
        self.assertEqual(list(display_events([first, second, early], policy="bounded")), [first, early])

    def test_normal_growth_is_immediate_and_reverted_edit_can_be_suppressed(self):
        from lab.experiments.dictation.live_display import display_events
        first = dict(type="provisional", utterance_id=1, text="hello", emitted_seconds=.4)
        second = dict(first, text="你好", emitted_seconds=.8)
        third = dict(first, text="hello world", emitted_seconds=1.2)
        final = dict(third, type="final", emitted_seconds=2.)
        self.assertEqual(list(display_events([first, second, third, final], policy="bounded")),
                         [first, third, final])

    def test_second_preview_resets_at_each_endpoint(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        clip = [1] * (16 * FRAME) + [0] * (8 * FRAME)
        result = list(schedule(clip * 2, second_frames=4))
        self.assertEqual([end // FRAME for _, end, _ in result], [6, 10, 16, 24, 30, 34, 40, 48])
        self.assertEqual([end // FRAME for _, end, final in result if final], [24, 48])


class EndpointProbeTests(unittest.TestCase):
    def test_only_silent_gaps_are_allowed(self):
        from lab.experiments.dictation.endpoint_probe import segments
        events = [dict(type="run_start", sample_rate=16000),
                  dict(type="provisional", utterance_id=1, reason="endpoint", start=.5, end=1),
                  dict(type="final", utterance_id=1), dict(type="run_end", received_samples=16000)]
        self.assertEqual(segments(events, [0] * 8000 + [1] * 8000), [(8000, 16000)])
        with self.assertRaisesRegex(ValueError, "coverage"):
            segments(events, [1] * 16000)
        with self.assertRaisesRegex(ValueError, "final"):
            segments(events[:2] + events[-1:], [0] * 16000)


class EndpointLanguageTests(unittest.TestCase):
    def test_only_final_decode_receives_the_override(self):
        from unittest.mock import patch
        from lab.experiments.dictation.mlx_live_probe import replay, FRAME
        from types import SimpleNamespace
        import numpy as np
        calls = []

        class Decoder:
            def generate(self, pcm, language, **kwargs):
                calls.append(language)
                return SimpleNamespace(text="ok", segments=[{}], language=["English"], generation_tokens=1)

        rows = []
        with patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Decoder(), np.ones(13 * FRAME), lambda _: None, rows.append, final_language="Chinese")
        self.assertEqual(calls, [None, None, "Chinese"])
        self.assertEqual(rows[0]["final_language"], "Chinese")
        self.assertEqual(rows[-2]["type"], "final")

    def test_lag_guard_skips_only_provisional_compute(self):
        import numpy as np
        from types import SimpleNamespace
        from unittest.mock import patch
        from lab.experiments.dictation.mlx_live_probe import replay, FRAME

        now = [0.]
        calls = []

        def advance(seconds):
            now[0] += seconds

        class Decoder:
            def generate(self, pcm, **kwargs):
                calls.append(len(pcm))
                advance(.75)
                return SimpleNamespace(text="ok", segments=[{}], language=["English"], generation_tokens=1)

        rows = []
        with patch("lab.experiments.dictation.mlx_live_probe.time.sleep", side_effect=advance), \
                patch("lab.experiments.dictation.mlx_live_probe.time.monotonic", side_effect=lambda: now[0]):
            replay(Decoder(), np.ones(13 * FRAME), lambda _: None, rows.append, max_preview_lag_ms=160)
        self.assertEqual(calls, [6 * FRAME, 13 * FRAME])
        self.assertEqual(rows[-1]["stale_previews"][0]["end_sample"], 12 * FRAME)
        self.assertEqual(rows[-2]["type"], "final")
        self.assertEqual(rows[-2]["received_samples"], 13 * FRAME)


class ContinuousMeetingTests(unittest.TestCase):
    def test_excerpt_never_stops_during_an_overlapping_turn(self):
        from lab.benchmarks.continuous_replay import excerpt_end
        words = [dict(start=58, end=63), dict(start=59, end=66), dict(start=65, end=68),
                 dict(start=69, end=73)]
        self.assertEqual(excerpt_end(words), 68.5 * 16000)
        with self.assertRaises(ValueError):
            excerpt_end(words[:3])

    def test_unrelated_or_late_finals_cannot_get_timely_credit(self):
        from lab.benchmarks.continuous_replay import deadline_counts
        words = [dict(start=0, end=2, text="甲乙"), dict(start=2, end=4, text="丙丁")]
        finals = [dict(start=0, end=2, emitted_seconds=4, text="甲"),
                  dict(start=2, end=5, emitted_seconds=6.01, text="乙丙")]
        self.assertEqual(deadline_counts(words, finals),
                         dict(reference=4, matching_in_range=2, matching_within_2s=1))


class EarlyCommitTests(unittest.TestCase):
    def test_conflicting_prefix_is_reported_without_rewriting_final(self):
        from lab.experiments.dictation.preview_commit import commit_screen
        events = [dict(type=kind, utterance_id=1, text=text, emitted_seconds=t)
                  for t, (kind, text) in enumerate([("provisional", "甲乙"), ("provisional", "甲乙丙"),
                                                    ("provisional", "甲乙丙丁"), ("final", "甲丙丁")])]
        stamps, conflicts = commit_screen(events, 2, 0)
        self.assertEqual(stamps, [3, 3, 3])
        self.assertEqual(conflicts, [dict(id=1, length=2, common=1)])
        self.assertEqual(events[-1]["text"], "甲丙丁")
        with self.assertRaises(ValueError):
            commit_screen(events[:-1], 2, 0)

    def test_extension_keeps_original_commit_time(self):
        from lab.experiments.dictation.preview_commit import commit_screen
        events = [dict(type=kind, utterance_id=1, text=text, emitted_seconds=t)
                  for t, (kind, text) in enumerate([("provisional", "甲乙"), ("provisional", "甲乙丙"),
                                                    ("provisional", "甲乙丙丁"), ("final", "甲乙丙丁")])]
        self.assertEqual(commit_screen(events, 2, 1), ([1, 2, 3, 3], []))


class ReplayIntegrityTests(unittest.TestCase):
    def test_pause_deadline_starts_at_first_dip_and_cannot_slide(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        loud, low = [.2]*FRAME, [.01]*FRAME
        # The relative dip stays above the ordinary RMS endpoint threshold.
        samples = loud*10 + low*2 + loud*6 + low*2 + loud*40
        def ends(audio, **kw):
            return [b//FRAME for a,b,f in schedule(audio, max_seconds=4, **kw) if f]
        self.assertEqual(ends(samples), [50, 60])
        self.assertEqual(ends(samples, pause_deadline=True), [26, 60])
        self.assertEqual(ends(samples[:26*FRAME]+low*34, pause_deadline=True)[0], 26)
        self.assertEqual(ends(loud*10 + low + loud*49, pause_deadline=True), [50, 60])

    def test_long_silence_closes_before_deadline_without_losing_next_onset(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        samples = ([.2]*8 + [0.0]*9 + [.1]*20)
        events = schedule([x for x in samples for _ in range(FRAME)], max_seconds=4,
                          quiet_frames=4, pause_deadline=True)
        self.assertEqual([(a//FRAME,b//FRAME) for a,b,f in events if f], [(0,12),(17,37)])


    def test_intervals_must_follow_declared_policy(self):
        from lab.benchmarks.continuous_replay import verify_intervals
        from lab.experiments.dictation.mlx_live_probe import RATE
        samples = [.02] * (3 * RATE)
        clips = [dict(start=0, end=2), dict(start=2, end=3)]
        verify_intervals(clips, samples, RATE, dict(max_seconds=2))
        with self.assertRaisesRegex(ValueError, "endpoint coverage"):
            verify_intervals(clips, samples, RATE, dict(max_seconds=4))

    def test_replay_settings_bind_pcm_and_ignore_duration(self):
        import hashlib
        import numpy as np
        from lab.benchmarks.continuous_replay import verified_settings
        pcm = np.array([0., .5], dtype="<f4")
        start = dict(duration=1, probe_sha256="b" * 64, pcm_f32_sha256=hashlib.sha256(pcm.tobytes()).hexdigest())
        self.assertEqual(verified_settings(start, pcm), verified_settings(dict(start, duration=2), pcm))
        self.assertNotEqual(verified_settings(start, pcm), verified_settings(dict(start, quiet_frames=4), pcm))
        for legacy in (False, True):
            with self.assertRaisesRegex(ValueError, "PCM"):
                verified_settings(start, -pcm, legacy=legacy)
        with self.assertRaisesRegex(ValueError, "probe"):
            verified_settings(dict(start, probe_sha256=""), pcm)

    def test_historical_probe_requires_opt_in(self):
        import numpy as np
        from lab.benchmarks.continuous_replay import verified_settings
        pcm = np.zeros(2)
        with self.assertRaisesRegex(ValueError, "PCM"):
            verified_settings({}, pcm)
        self.assertEqual(verified_settings({}, pcm, legacy=True),
                         dict(adaptive=False, quiet_frames=8, max_seconds=10))

    def test_soft_limit_uses_only_observed_pause_and_keeps_all_audio(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        loud, quiet = [.02] * FRAME, [.0001] * FRAME
        samples = loud * 15 + quiet * 2 + loud * 8 + quiet * 2 + loud * 37 + quiet + loud
        def ends(soft):
            return [(a // FRAME, b // FRAME) for a, b, final in
                    schedule(samples, quiet_frames=4, max_seconds=4, soft_limit=soft) if final]
        self.assertEqual(ends(True), [(0, 27), (27, 65), (65, 66)])
        self.assertEqual(ends(False), [(0, 50), (50, 66)])

    def test_relative_pause_is_causal_and_keeps_the_dip(self):
        from lab.experiments.dictation.mlx_live_probe import FRAME, schedule
        loud = [.1] * (19 * FRAME)
        softer = [.01] * FRAME
        for tail in ([.1] * FRAME, [.0001] * FRAME):
            events = list(schedule(loud + softer + tail, relative_pause=True))
            finals = [(a, b) for a, b, final in events if final]
            self.assertEqual(finals, [(0, 20*FRAME), (20*FRAME, 21*FRAME)])
        self.assertEqual(sum(final for _, _, final in schedule(loud + softer + softer)), 1)

    def test_context_suffix_requires_the_entire_previous_segment(self):
        from lab.experiments.recognition.context_score import suffix
        self.assertEqual(suffix("上周开会", "上周开会讨论预算", "预算", 4), "讨论预算")
        self.assertEqual(suffix("上周开会", "本周开会讨论预算", "预算", 4), "预算")
        self.assertEqual(suffix("上周开会", "上周开会", "预算", 4), "预算")
        self.assertEqual(suffix("好", "好再见", "预算", 4), "预算")

    def test_live_context_returns_original_suffix_or_falls_back(self):
        from lab.experiments.dictation.mlx_live_probe import context_tail
        self.assertEqual(context_tail("今天开会。", "今天，开会，明天不去！"), "明天不去！")
        self.assertIsNone(context_tail("今天开会。", "今天开会。"))
        self.assertIsNone(context_tail("今天不开会", "今天开会，明天不去！"))
        self.assertIsNone(context_tail("对", "对，明天不去！"))

    def test_live_context_uses_previous_audio_without_revising_the_final(self):
        from argparse import Namespace
        from unittest.mock import patch
        import numpy as np
        from lab.experiments.dictation.mlx_live_probe import RATE, replay
        lengths = []
        events = []

        class Model:
            def generate(self, samples, **kwargs):
                lengths.append(len(samples))
                texts = {1: "今天开会。", 2: "今天开会，明天不去。", 3: "改了前文", 4: "后天出发。"}
                return Namespace(text=texts[len(lengths)], segments=[{}], language=["Chinese"], generation_tokens=2)

        with patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Model(), np.ones(6 * RATE), lambda _: None, events.append,
                   first_frames=30, max_seconds=2, use_context=True)
        finals = [e for e in events if e["type"] == "final"]
        self.assertEqual(lengths, [2*RATE, 4*RATE, 4*RATE, 2*RATE])
        self.assertEqual([e["text"] for e in finals], ["今天开会。", "明天不去。", "后天出发。"])
        self.assertEqual([e["context_accepted"] for e in finals], [False, True, False])

    def test_rollback_avoids_split_unicode_and_short_prefix(self):
        from lab.experiments.dictation.rollback_probe import retained

        class Tokenizer:
            def encode(self, text, add_special_tokens):
                return list(text.encode())

            def decode(self, tokens):
                return bytes(tokens).decode(errors="replace")

        self.assertEqual(retained(Tokenizer(), "测试", 1), "测")
        self.assertEqual(retained(Tokenizer(), "测试", 6), "")
        with self.assertRaises(ValueError):
            retained(Tokenizer(), "测试", 0)

    def test_native_control_requires_exact_nonoverlapping_coverage(self):
        from lab.experiments.dictation.native_endpoint_control import schedule
        a = dict(type="provisional", reason="endpoint", utterance_id=1, start=0, end=1)
        b = dict(a, utterance_id=2, start=1, end=2)
        end = dict(type="run_end", received_samples=32000)
        self.assertEqual(schedule([a, b, end], 32000), [(0, 16000), (16000, 32000)])
        for changed in (dict(b, start=1.1), dict(b, start=.9), dict(b, end=1.9)):
            with self.assertRaises(ValueError):
                schedule([a, changed, end], 32000)

    def test_onset_audit_excludes_retracted_and_early_matches(self):
        from lab.validation.onset_audit import openings
        words = [dict(start=1, end=3, text="下午见"), dict(start=4, end=5, text="再见")]
        events = [dict(type=kind, utterance_id=1, start=0, end=3, text=text, emitted_seconds=t)
                  for kind, text, t in [("provisional", "下午", 1.5), ("provisional", "下次", 1.8),
                                        ("final", "下午见", 3.1)]]
        self.assertEqual([o["status"] for o in openings(words, events)], ["late", "missing_or_changed"])
        events[1]["text"] = "下午见"
        self.assertEqual(openings(words, events)[0]["status"], "stable")
        events[0]["emitted_seconds"] = .9
        self.assertEqual(openings(words, events)[0]["status"], "early")

    def test_onset_audit_rejects_text_entirely_outside_speech(self):
        from lab.validation.onset_audit import openings
        words = [dict(start=2, end=3, text="你好")]
        events = [dict(type="final", utterance_id=1, start=0, end=2, text="你好", emitted_seconds=2.1)]
        self.assertEqual(openings(words, events)[0]["status"], "outside_interval")

    def test_conditioned_history_is_bounded_and_does_not_drop_current_audio(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import sys
        import numpy as np
        from lab.experiments.dictation.mlx_live_probe import RATE, replay, LARGE_ID, IncompleteGeneration
        events, calls = [], []

        class Model:
            _model = None

            def generate(self, samples, **kwargs):
                return SimpleNamespace(text="独立。", segments=[{}], generation_tokens=3, language=["Chinese"])

        def continuation(model, samples, prefix, mx, *, max_tokens, language):
            self.assertEqual(max_tokens, 32)
            self.assertEqual(language, "Chinese")
            calls.append((len(samples), prefix))
            if len(calls) == 4:
                raise IncompleteGeneration("exhausted")
            return prefix + "续。", 2

        core = SimpleNamespace()
        with patch.dict(sys.modules, {"mlx": SimpleNamespace(core=core), "mlx.core": core}), \
                patch("lab.experiments.dictation.rollback_probe.continuation", continuation), \
                patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Model(), np.ones(8*RATE), lambda _: None, events.append, first_frames=30,
                   model_id=LARGE_ID, language="Chinese", final_language="Chinese", max_seconds=1.6, history=3,
                   history_tokens=32)
        finals = [e for e in events if e["type"] == "final"]
        self.assertEqual([e["text"] for e in finals], ["独立。", "续。", "续。", "续。", "独立。"])
        self.assertEqual([n for n, _ in calls], [51200, 76800, 102400, 102400])
        self.assertEqual(calls[-1][1], "续。续。续")
        self.assertFalse(finals[-1]["history_accepted"])
        self.assertEqual(finals[-1]["end"], 8.0)
        self.assertEqual(events[-1]["history_exhausted"], [
            dict(utterance_id=5, end_sample=8*RATE, final=True)])

    def test_small_model_history_preview_preserves_identity_and_final_audio(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import sys
        import numpy as np
        from lab.experiments.dictation.mlx_live_probe import FRAME, Q8_ID, replay

        events, sizes = [], []
        core = SimpleNamespace()
        model = SimpleNamespace(_model=None, generate=lambda *a, **kw: SimpleNamespace(
            text="开头。", segments=[{}], generation_tokens=3, language=["Chinese"]))

        def continuation(model, samples, prefix, mx, *, max_tokens, language):
            sizes.append(len(samples))
            return prefix + "接着", 2

        with patch.dict(sys.modules, {"mlx": SimpleNamespace(core=core), "mlx.core": core}), \
                patch("lab.experiments.dictation.rollback_probe.continuation", continuation), \
                patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(model, np.ones(30*FRAME), lambda _: None, events.append, model_id=Q8_ID,
                   language="Chinese", final_language="Chinese", history=3, history_preview=True,
                   max_seconds=1.8, first_frames=4)
        self.assertEqual(events[0]["model"], Q8_ID)
        self.assertTrue(events[0]["history_preview"])
        self.assertEqual(sizes, [27*FRAME, 30*FRAME])
        self.assertEqual([(e["end"], e["text"]) for e in events if e["type"] == "final"],
                         [(1.84, "开头。"), (2.4, "接着")])
        self.assertTrue(any(e.get("reason") == "streaming" and e["text"] == "接着" for e in events))

    def test_history_rejects_unknown_model_and_rollback_rejects_small_model(self):
        from lab.experiments.dictation.mlx_live_probe import Q8_ID, replay
        for opts, reason in [(dict(model_id="unknown", history=3), "verified"),
                             (dict(model_id=Q8_ID, preview_rollback=5), "1.7B")]:
            with self.assertRaisesRegex(ValueError, reason):
                replay(None, [1.0], None, self.fail, language="Chinese", final_language="Chinese", **opts)

    def test_history_supports_automatic_final_language(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import sys
        import numpy as np
        from lab.experiments.dictation.mlx_live_probe import RATE, replay, LARGE_ID
        events, languages = [], []

        class Model:
            _model = None

            def generate(self, samples, **kwargs):
                languages.append(kwargs["language"])
                return SimpleNamespace(text="mixed", segments=[{}], generation_tokens=2,
                                       language=["Chinese"])

        core = SimpleNamespace()
        with patch.dict(sys.modules, {"mlx": SimpleNamespace(core=core), "mlx.core": core}), \
                patch("lab.experiments.dictation.rollback_probe.continuation") as continuation, \
                patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Model(), np.ones(RATE), lambda _: None, events.append, first_frames=30,
                   model_id=LARGE_ID, language="Chinese", final_language="auto", history=3)
        self.assertEqual([e["final_language"] for e in events if e["type"] == "run_start"], ["auto"])
        self.assertEqual([e["text"] for e in events if e["type"] == "final"], ["mixed"])
        continuation.assert_not_called()
        self.assertEqual(languages, [None])

    def test_long_skipped_silence_resets_history(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import sys
        import numpy as np
        from lab.experiments.dictation.mlx_live_probe import FRAME, replay, LARGE_ID
        events = []

        class Model:
            _model = None

            def generate(self, samples, **kwargs):
                return SimpleNamespace(text="原音", segments=[{}], generation_tokens=3, language=["Chinese"])

        core = SimpleNamespace()
        audio = np.repeat([1.0] + [0.0]*25 + [1.0], FRAME)
        with patch.dict(sys.modules, {"mlx": SimpleNamespace(core=core), "mlx.core": core}), \
                patch("lab.experiments.dictation.rollback_probe.continuation") as continuation, \
                patch("lab.experiments.dictation.mlx_live_probe.time.sleep"):
            replay(Model(), audio, lambda _: None, events.append, model_id=LARGE_ID,
                   language="Chinese", final_language="Chinese", history=3, history_preview=True)
        continuation.assert_not_called()
        self.assertEqual([e["text"] for e in events if e["type"] == "final"], ["原音", "原音"])

    def test_overlap_audit_uses_half_open_speaker_intervals(self):
        from lab.validation.onset_audit import openings
        words = [dict(start=0, end=2, text="上午", speaker="a"),
                 dict(start=1, end=2, text="下午", speaker="b"),
                 dict(start=2, end=3, text="明天", speaker="b")]
        events = [dict(type="final", utterance_id=1, start=0, end=3, text="上午下午明天", emitted_seconds=3)]
        self.assertEqual([row["overlap_at_start"] for row in openings(words, events)], [False, True, False])
