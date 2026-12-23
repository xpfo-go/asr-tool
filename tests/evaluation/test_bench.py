import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

from lab.benchmarks import cli, evaluate
from lab.benchmarks.backends import Backend
from lab.benchmarks.plan import expand, MODELS, Variant
from lab.reports.comparison import compare, read_run, regressions, save


def parse(*args):
    return cli.plan(cli.parser().parse_args(args))


class PlanTests(unittest.TestCase):
    def test_transformers_resume_checks_worker_inventory_independently_of_whisper(self):
        spec, variants, adapters = parse("run", "--model", "qwen-0.6b", "--devices", "auto")
        binary = Path(__file__)
        runner = Backend(variants[0], binary, Path("weights"), "qwen-0.6b")
        runtime = dict(torch="2.10", transformers="5.27", cuda="12.8",
                       devices=[dict(index=0, name="test", total_bytes=100, uuid="a")])
        plan = dict(device="cuda", runtimes={"cuda": runtime})

        def probe(command, **kwargs):
            if command[1] == "hardware":
                return json.dumps(dict(devices=[dict(backend="cpu", name="test", ready=True)]))
            if command[1] == "models":
                return json.dumps(plan)
            return "asr-tool test"

        with tempfile.TemporaryDirectory() as temp, patch.object(cli, "resource_identity", return_value={}), \
                patch.object(cli, "setup", return_value=({variants[0]: runner}, binary)), \
                patch.object(cli.subprocess, "check_output", side_effect=probe):
            def prepare(resume):
                return cli._prepare_runners(spec, variants, adapters, Path(temp), resume)[variants[0]]

            prepared = prepare(False)
            settings = dict(engine="qwen-transformers", selected_backend="cuda", gpu="test", gpu_index=0,
                            gpu_total_bytes=100, gpu_uuid="a", torch_version="2.10",
                            transformers_version="5.27", cuda_runtime="12.8")
            self.assertEqual(prepared.execution(settings)["selected"], "cuda")
            with self.assertRaisesRegex(ValueError, "CUDA device"):
                prepared.execution(dict(settings, gpu_index=1))
            plan["device"] = "cpu"  # Routing can change without changing the inventory.
            prepare(True)
            runtime["torch"] = "changed"
            with self.assertRaisesRegex(ValueError, "runtime"):
                prepare(True)
            runtime["torch"] = "2.10"
            runtime["devices"][0]["uuid"] = "b"
            with self.assertRaisesRegex(ValueError, "runtime"):
                prepare(True)

    def test_external_adapter_does_not_require_product_resources(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(sys.executable)
            spec, variants, adapters = parse("run", "--model", "fixture", "--adapter", "fixture",
                                             str(binary), temp)
            with patch.object(cli, "resource_identity", side_effect=AssertionError):
                for resume in (False, True):
                    runners = cli._prepare_runners(spec, variants, adapters, Path(temp), resume)
                    self.assertEqual(runners[variants[0]].binary, binary)

    def test_runtime_resources_follow_product_layout_and_detect_stale_key(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(
                cli.subprocess, "check_output", return_value=b"{}") as paths:
            root = Path(temp)
            binary = root / "Release/asr-tool.exe"
            binary.parent.mkdir()
            key = root / "asr-resources/resource.key"
            key.parent.mkdir()
            key.write_bytes(b"first")
            before = cli.resource_identity(binary)
            self.assertEqual(before, cli.resource_identity(root / "asr-tool"))
            key.write_bytes(b"second")
            self.assertNotEqual(before, cli.resource_identity(binary))
            local = binary.parent / "asr-resources"
            local.mkdir()
            with self.assertRaisesRegex(ValueError, "resource.key"):
                cli.resource_identity(binary)
            (local / "resource.key").write_bytes(b"first")
            self.assertEqual(before, cli.resource_identity(binary))
            (local / "worker.py").write_bytes(b"changed")
            self.assertNotEqual(before, cli.resource_identity(binary))
            paths.return_value = json.dumps({"resources": str(key.parent)})
            self.assertEqual(cli.resource_identity(binary), cli.resource_identity(root / "asr-tool"))

    def test_transformers_matrix_uses_product_cli_and_checks_device(self):
        _, variants, _ = parse("compare", "--models", "qwen-0.6b,qwen-1.7b",
                               "--devices", "cuda,cpu", "--language", "en")
        self.assertEqual([v.label for v in variants], [
            "qwen-0.6b-cuda-en", "qwen-0.6b-cpu-en", "qwen-1.7b-cuda-en", "qwen-1.7b-cpu-en"])
        runner = Backend(variants[0], Path("cli"), Path("model"), "qwen-0.6b")
        self.assertEqual(runner.command(["cli", "audio.wav", "-o", "out.json"]),
                         ["cli", "audio.wav", "--qwen", "-l", "en", "-o", "out.json"])
        env = runner.environment()
        self.assertEqual((env["ASR_QWEN_DEVICE"], env["ASR_QWEN_SIZE"]), ("cuda", "0.6b"))
        settings = dict(engine="qwen-transformers", selected_backend="cuda", language="English",
                        requested_backend="cuda", model_device="cuda:0", gpu_index=0,
                        window_seconds=60, window_policy="fixed_nonoverlapping", temperature=0)
        runner.validate(dict(settings=settings, decoding_settings=settings))
        settings["model_device"] = "cpu"
        with self.assertRaises(ValueError):
            runner.validate(dict(settings=settings, decoding_settings=settings))
        settings["selected_backend"] = "cpu"
        with self.assertRaises(ValueError):
            runner.validate(dict(settings=settings, decoding_settings=settings))
        for option in (["--devices", "metal"], ["--window-seconds", "30"]):
            with self.assertRaises(ValueError):
                parse("run", "--model", "qwen-0.6b", *option)

    def test_resume_ignores_free_memory_but_rejects_a_different_device(self):
        spec, variants, adapters = parse("run", "--model", "whisper-turbo")
        record = cli._plan_record(spec, variants)
        device = dict(backend="cpu", name="first", ready=True, total_bytes=100, free_bytes=80)
        binary = Path(__file__)
        runners = {variants[0]: SimpleNamespace(binary=binary)}

        def probe(command, **kwargs):
            if command == [binary, "hardware"]:
                return json.dumps({"devices": [device]})
            self.assertEqual(command, [binary, "--version"])
            return "asr-tool test"

        with tempfile.TemporaryDirectory() as tmp, patch.object(
                cli, "_plan_record", side_effect=lambda *_: record.copy()), patch.object(
                cli, "setup", return_value=(runners, binary)), patch.object(
                cli, "resource_identity", return_value={"resource.key": "first"}) as resources, patch.object(
                cli.subprocess, "check_output", side_effect=probe):
            output = Path(tmp)
            cli._prepare_runners(spec, variants, adapters, output, resume=False)
            original = (output / "plan.json").read_bytes()
            device["free_bytes"] = 50
            cli._prepare_runners(spec, variants, adapters, output, resume=True)
            resources.return_value = {"resource.key": "changed"}
            with self.assertRaisesRegex(ValueError, "runtime resources"):
                cli._prepare_runners(spec, variants, adapters, output, resume=True)
            device["name"] = "second"
            with self.assertRaisesRegex(ValueError, "different inference devices"):
                cli._prepare_runners(spec, variants, adapters, output, resume=True)
            self.assertEqual((output / "plan.json").read_bytes(), original)

    def test_default_and_explicit_mlx_defaults(self):
        _, variants, _ = parse("run", "--suite", "mixed")
        self.assertEqual(variants, [Variant("qwen-1.7b-q8", 60, "zh")])
        _, variants, _ = parse("compare", "--models", "whisper-turbo,qwen-1.7b-q8")
        self.assertEqual(variants[0].label, "whisper-turbo")
        self.assertEqual(variants[1].label, "qwen-1.7b-q8-60s-zh")

    def test_capabilities_and_model_specific_options(self):
        cohere = MODELS["cohere-2b-q8"].capabilities()
        self.assertEqual(cohere["resources"][0]["license"], "Apache-2.0")
        self.assertEqual(cohere["timestamps"], "optional_words")
        _, variants, _ = parse("run", "--model", "cohere-2b-q8", "--warm-runs", "2", "--word-timestamps")
        self.assertEqual(variants[0].label, "cohere-2b-q8-35s-zh-words-warm2")
        for args in [("--warm-runs", "-1"), ("--warm-runs", "1", "--quality-only"),
                     ("--word-timestamps",), ("--model", "whisper-turbo", "--warm-runs", "1"),
                     ("--pipeline", "transcription", "--resume", "a"),
                     ("--model", "cohere-2b-q8", "--window-seconds", "60")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                parse("run", *args)

    def test_whisper_device_ablation(self):
        _, variants, _ = parse("compare", "--models", "whisper-turbo", "--devices", "metal,cpu")
        self.assertEqual([v.label for v in variants], ["whisper-turbo-metal", "whisper-turbo-cpu"])
        backend = Backend(variants[0], Path("bin"), Path("weights"), "whisper")
        self.assertEqual(backend.command(["asr-tool"]), ["asr-tool", "--whisper-device", "metal"])
        settings = {"engine": "whisper.cpp", "selected_backend": "metal"}
        backend.validate({"decoding_settings": settings})
        log = ("whisper_backend_init_gpu: no GPU found\nwhisper_init_with_params_no_state: use gpu = 1\n"
               "whisper_backend_init_gpu: using Metal backend\n")
        backend.validate_device_log(settings, log)
        with self.assertRaises(ValueError):
            backend.validate_device_log(settings, log + "whisper_backend_init_gpu: failed to initialize Metal")
        with self.assertRaises(ValueError):
            backend.validate_device_log({"selected_backend": "cpu"}, log)
        with self.assertRaises(ValueError):
            backend.validate({"decoding_settings": dict(settings, selected_backend="cpu")})
        for model, devices in [("whisper-turbo", "cpu,cpu"), ("whisper-turbo", "gpu"),
                               ("qwen-1.7b-q8", "cpu"), ("whisper-turbo", "")]:
            with self.subTest(model=model, devices=devices), self.assertRaises(ValueError):
                parse("run", "--model", model, "--devices", devices)

    def test_native_weight_size_excludes_unrelated_cached_models(self):
        runner = Backend(Variant("whisper-turbo"), Path("a"), Path("b"), "whisper")
        self.assertEqual(runner.weight_bytes({"stream/model.onnx": {"bytes": 42}}),
                         MODELS["whisper-turbo"].capabilities()["weights_bytes"])

    def test_ablation_order_and_size(self):
        spec = {"suite": "mixed", "models": ["qwen-0.6b-q8", "qwen-1.7b-q8"],
                "repeat": 3, "parameters": {"window_seconds": [60, 20], "language": ["zh", "auto"]}}
        variants = expand(spec)
        self.assertEqual(len(variants), 8)
        self.assertEqual(variants[0].window, 60)
        self.assertEqual(variants[-1].language, "auto")

    def test_unsupported_or_ambiguous_options_stop_before_build(self):
        for spec in [{"parameters": {"language": ["zh"]}, "models": ["whisper-turbo"]},
                     {"models": ["typo"]}, {"parameters": {"window_seconds": [30]}},
                     {"parameters": {"language": ["zh", "zh"]}}, {"repeat": 0}, {"repeat": True},
                     {"pipeline": "meeting"}, {"pipeline": "transcription"}, {"models": []},
                     {"case": "../control-silence-dev"}, {"case": "control-*-dev"}, {"test": 1}]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                expand(dict(suite="smoke", **spec))

    def test_not_allowed_to_select_reserved_recordings(self):
        with self.assertRaises(ValueError):
            parse("run", "--suite", "mixed", "--case", "ascend-spk17-ses1-mixed-acceptance")
        with self.assertRaises(ValueError):
            parse("regression", "--baseline", "../release")
        spec, variants, _ = parse("regression", "--baseline", "v3.0.0")
        self.assertEqual(spec["suite"], "office")
        self.assertEqual([v.name for v in variants], ["v3.0.0", "current"])

    def test_interface_checks_returned_settings(self):
        runner = Backend(Variant("qwen-1.7b-q8", 60, "zh"), Path("a"), Path("b"), "qwen", Path("python"))
        with self.assertRaises(ValueError):
            runner.validate(dict(settings={"window_seconds": 20, "temperature": 0,
                                           "window_policy": "fixed_nonoverlapping"}))


def row(name, length, errors, seconds=2):
    return dict(id=name, split="dev", reference_sha256="ref", audio_sha256=name, duration=10,
                reference_characters=length, character_errors=errors, elapsed_seconds=seconds,
                cer=errors / length if length else None, resources={"timing_consistent": True})


class ComparisonTests(unittest.TestCase):
    def test_mixed_auto_placement_preserves_quality_without_blending_speed(self):
        cpu = dict(row("a", 10, 2, 20), decoding_settings=dict(
            engine="qwen-transformers", requested_backend="auto", selected_backend="cpu"))
        gpu = dict(row("a", 10, 1, 2), decoding_settings=dict(
            engine="qwen-transformers", requested_backend="auto", selected_backend="cuda", gpu_index=0))
        result = compare({"auto": [[cpu], [gpu]]})
        metrics = result["auto"]["metrics"]
        self.assertTrue(metrics["mixed_devices"])
        self.assertEqual(metrics["cer"], .15)
        self.assertEqual({e["selected"]: e["count"] for e in metrics["executions"]}, {"cpu": 1, "cuda": 1})
        for key in ("seconds", "rtf", "load_seconds", "decode_seconds", "warm_seconds", "warm_rtf"):
            self.assertIsNone(metrics[key])
        with tempfile.TemporaryDirectory() as folder:
            save(Path(folder), {"test": result})
            self.assertIn("混合设备", (Path(folder) / "comparison.md").read_text())
        for field, value in (("gpu_index", 1), ("torch_version", "changed"), ("dtype", "float32")):
            changed = dict(gpu, decoding_settings=dict(gpu["decoding_settings"], **{field: value}))
            self.assertIsNone(compare({"auto": [[gpu], [changed]]})["auto"]["metrics"]["seconds"])
        same = dict(gpu, decoding_settings=dict(gpu["decoding_settings"], peak_allocated_bytes=123))
        self.assertEqual(compare({"auto": [[gpu], [same]]})["auto"]["metrics"]["seconds"]["p50"], 2)

    def test_weighted_paired_results_and_outliers(self):
        a, b = row("a", 10, 2), row("b", 90, 3)
        c, d = row("a", 10, 3), row("b", 90, 0, 4)
        result = compare({"base": [[a, b], [a, b]], "new": [[d, c], [c, dict(d, elapsed_seconds=6)]]})
        self.assertEqual(result["base"]["metrics"]["cer"], .05)
        self.assertAlmostEqual(result["new"]["delta"]["cer"], -.02)
        self.assertEqual(result["new"]["metrics"]["seconds"], {"p50": 7, "p95": 8})
        self.assertEqual(result["new"]["metrics"]["rtf"]["p50"], .35)
        self.assertEqual(result["new"]["character_error_delta"], {"a": 1, "b": -3})
        self.assertEqual(result["new"]["reference_only"]["best_per_file_cer"], .02)
        self.assertEqual(result["new"]["reference_only"]["best_with_baseline_cer"], .02)

    def test_quality_only_and_warm_do_not_report_single_pass_wall_time(self):
        original = dict(row("a", 100, 3), character_insertions=1, character_deletions=2, character_substitutions=0)
        quality = dict(original, resources={"quality_only": True, "timing_consistent": True})
        warm = dict(original, decoding_settings={"warm_seconds": [1, 2], "mlx_peak_bytes": 100})
        result = compare({"cold": [[original]], "quality": [[quality]], "warm": [[warm]]})
        for name in ("quality", "warm"):
            self.assertIsNone(result[name]["metrics"]["seconds"])
            self.assertNotIn("rtf_p50", result[name]["delta"])
        self.assertEqual(result["quality"]["metrics"]["deletions"], 2)
        self.assertEqual(result["warm"]["metrics"]["warm_rtf"], .15)
        self.assertEqual(result["warm"]["metrics"]["warm_seconds"]["p95"], 2)
        with self.assertRaisesRegex(ValueError, "warm replay"):
            compare({"a": [[original], [warm]]})

    def test_empty_reference_insertions_and_invalid_clocks(self):
        a = row("silence", 0, 0)
        b = dict(row("silence", 0, 4), resources={"timing_consistent": False})
        result = compare({"base": [[a]], "new": [[b]]})["new"]
        self.assertIsNone(result["metrics"]["cer"])
        self.assertIsNone(result["metrics"]["rtf"])
        self.assertEqual(result["delta"]["nonspeech_insertions"], 4)
        self.assertNotIn("reference_only", result)

    def test_no_intersection_or_mixed_splits(self):
        a = row("a", 10, 2)
        for bad in [[], [a, a], [dict(a, audio_sha256="different")], [dict(a, reference_sha256="different")],
                    [dict(a, split="validation")], [dict(a, speaker_scoring_applicable=True)]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                compare({"a": [[a]], "b": [bad]})

    def test_quality_gate_separates_timing_from_text_changes(self):
        base = row("a", 100, 3)
        slower = dict(base, elapsed_seconds=3)
        result = compare({"base": [[base]], "slow": [[slower]], "worse": [[row("a", 100, 4)]]})
        self.assertEqual(result["slow"]["delta"]["seconds_p50"], 1)
        self.assertEqual(regressions({"mixed": result}), [("mixed", "worse", "cer")])

    def test_saved_results_require_same_scoring(self):
        with patch("lab.reports.comparison.read_run", side_effect=[
                (dict(scoring_packages={}, scoring_sources={"code": key}), []) for key in ("one", "two")]):
            with self.assertRaisesRegex(ValueError, "scoring versions"):
                cli.archive([Path("a"), Path("b")])


@unittest.skipIf(sys.platform == "win32", "POSIX executable fixture")
class AdapterTests(unittest.TestCase):
    def test_real_local_process_to_verified_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "fixture"
            binary.write_text(f"#!{sys.executable}\n" + """
import sys, json, wave
from pathlib import Path
from types import SimpleNamespace
with wave.open(sys.argv[1]) as wav:
    seconds = wav.getnframes() / wav.getframerate()
assert sys.argv[2] == '-m' and sys.argv[-1] == '--no-speakers'
Path(sys.argv[sys.argv.index('-o')+1]).write_text(json.dumps({
    'model': 'fixture', 'language': 'zh', 'segments': [], 'text': '',
    'duration': seconds, 'decoding_settings': {}}))
""")
            binary.chmod(0o700)
            weights = root / "weights"
            weights.mkdir()
            (weights / "fixture.bin").write_bytes(b"test")
            output = root / "reports"
            output.mkdir()
            spec, variants, adapters = parse("run", "--model", "fixture", "--adapter", "fixture",
                                              str(binary), str(weights), "--case", "control-silence-dev")
            # Only the tiny synthetic worker runs here. Production memory handling is tested separately.
            with patch.object(evaluate, "CACHE", root), patch(
                "lab.validation.provenance.memory_pressure_level", return_value=1):
                results = cli.execute(spec, variants, adapters, output)
            save(output, results)
            self.assertEqual(results["controls"]["fixture"]["metrics"]["nonspeech_insertions"], 0)
            directory = output / "controls-fixture-1"
            manifest, rows = read_run(directory)
            self.assertEqual(manifest["backend"]["name"], "fixture")
            self.assertEqual(rows[0]["model_weight_bytes"], 4)
            self.assertTrue((output / "comparison.md").exists())
            with patch.object(evaluate, "CACHE", root), patch.object(evaluate, "run_measured") as infer:
                self.assertEqual(cli.execute(spec, variants, adapters, output, resume=True), results)
                infer.assert_not_called()
                with self.assertRaisesRegex(ValueError, "changed spec"):
                    cli.execute(dict(spec, repeat=2), variants, adapters, output, resume=True)
            report = directory / "report.json"
            original = report.read_bytes()
            report.write_text("[]")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                read_run(directory)
            report.write_bytes(original)
            (directory / "control-silence-dev.log").write_text("modified")
            with self.assertRaisesRegex(ValueError, "identity changed"):
                read_run(directory)


class ReplayTests(unittest.TestCase):
    def test_chunk_integrity_budget_and_word_intervals(self):
        from lab.experiments.recognition.cohere_candidate import CheckedTokenizer, alignment_counts, segments
        parts = [dict(text="one", start=0, end=1, words=[dict(start=.1, end=.8)]),
                 dict(text="two", start=1, end=2, words=[])]
        result = SimpleNamespace(segments=parts, text="one two", unaligned_words=[{}], alignment_error=None)
        self.assertEqual("".join(p["text"] for p in segments(result, 2)), result.text)
        self.assertEqual(alignment_counts(parts, 2, result)["alignment_coverage"], .5)
        with self.assertRaises(ValueError):
            list(segments(result, 3))
        parts[0]["words"][0]["end"] = 8
        with self.assertRaises(ValueError):
            alignment_counts(parts, 2, result)
        with self.assertRaisesRegex(ValueError, "token budget"):
            CheckedTokenizer(None, 2).decode([0, 1])

    def test_live_summary_weights_by_length_and_handles_unpaced(self):
        from lab.benchmarks.streaming import summary
        def sample(length, errors):
            score = dict(length=length, errors=errors)
            return dict(id=str(length), provisional_cer=score, final_cer=score, provisional_wer=score, final_wer=score,
                        provisional_english=score, final_english=score,
                        utterance_onset_to_text_p95_seconds=None, utterance_end_to_final_p95_seconds=None,
                        endpoint_wait_p95_seconds=None, post_cut_wait_p95_seconds=None,
                        ends_late_by_cut=None, ends_late_after_cut=None,
                        reference_units=2, cuts_within_2s=1, input_wait_p95_seconds=2.2,
                        onsets_without_output=1, ends_without_text=0, resources=dict(peak_sampled_tree_rss_bytes=3))
        result = summary([sample(10, 1), sample(90, 3)])
        self.assertEqual(result["first_cer"], .04)
        self.assertEqual((result["final_errors"], result["reference_characters"]), (4, 100))
        self.assertEqual(result["missed_onsets"], 2)
        self.assertIsNone(result["worst_final_p95"])

    def test_english_word_across_endpoint_uses_display_hint(self):
        from lab.benchmarks.live_evaluate import display_text
        self.assertEqual(display_text({1: {"text": "audio"}, 2: {"text": "book", "join_previous": True},
                                       3: {"text": "review"}}), "audiobook review")

    def test_live_orchestration_uses_matching_cases_and_respects_endpoint_mode(self):
        from lab.benchmarks import streaming
        args = cli.parser().parse_args(["live", "--restart", "--models", "x-asr", "--unpaced",
                                         "--review", "none", "--endpoint-ms", "800"])
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = [dict(id="a", reference_sha256="same")]
            (root / "live_replay_candidate").touch()
            with (patch.object(streaming.sys, "platform", "darwin"),
                  patch.object(streaming.subprocess, "check_output", return_value=temp),
                  patch.object(streaming, "hardware", side_effect=[{"memory_pressure": "normal"},
                                                                {"memory_pressure": "warning"}, {}]),
                  patch.object(streaming.subprocess, "run"),
                  patch.object(streaming, "prepare_models", return_value=root) as prepare,
                  patch.object(evaluate, "checked_cases", return_value=([], {}, {"a": "same"})),
                  patch.object(streaming.live_evaluate, "run", return_value=rows) as replay,
                  patch.object(streaming, "summary", return_value={}),
                  patch.object(streaming, "markdown", return_value="test"),
                  patch("builtins.print")):
                streaming.run(args, root)
                request = replay.call_args.args[0]
                self.assertEqual(request.stream, "x-asr")
                self.assertFalse(request.continuous)
                self.assertTrue(request.unpaced)
                self.assertEqual(request.review, "none")
                self.assertEqual(request.endpoint_ms, 800)
                prepare.assert_called_once_with(root / "asr-tool", "x-asr")
                self.assertTrue((root / "comparison.md").exists())
                report = json.loads((root / "comparison.json").read_text())
                self.assertEqual(report["references"], {"a": "same"})
                model = report["models"]["x-asr"]
                self.assertEqual(model["hardware_before"]["memory_pressure"], "normal")
                self.assertEqual(model["hardware_after"]["memory_pressure"], "warning")
                rows[0]["reference_sha256"] = "changed"
                with self.assertRaisesRegex(ValueError, "selection changed"):
                    streaming.run(args, root)

    def test_pressure_grace_never_applies_to_critical_pressure(self):
        from lab.validation.provenance import run_measured, wait_for_memory
        with tempfile.TemporaryFile(mode="w+") as log, patch(
            "lab.validation.provenance.memory_pressure_level", return_value=4):
            with self.assertRaises(MemoryError):
                wait_for_memory(0)
            with self.assertRaisesRegex(MemoryError, "level 4"):
                run_measured([sys.executable, "-c", "import time; time.sleep(2)"], log, timeout=1,
                             stop_on_memory_pressure=True, warning_grace_seconds=15)


@unittest.skipUnless(sys.platform == "darwin", "macOS file delivery")
class PipelineTests(unittest.TestCase):
    def test_file_task_through_submission_storage_and_retrieval(self):
        import wave
        from lab.benchmarks.backends import FilePipeline
        from lab.experiments.recognition.mlx_qwen_candidate import LARGE_ID
        from lab.validation.provenance import sha256

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            case = root / "cases/test-dev"
            case.mkdir(parents=True)
            with wave.open(str(case / "audio.wav"), "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                wav.writeframes(bytes(32000))
            speaker = dict(speaker="a", start=0, end=1)
            digest = sha256(case / "audio.wav")
            (case / "reference.json").write_text(json.dumps(dict(
                id=case.name, corpus="office", split="dev", duration=1, audio_sha256=digest, text="你好",
                turns=[speaker], language="zh", words=[dict(speaker, text="你好")])))
            binary = root / "fixture"
            binary.write_text(f"#!{sys.executable}\nmodel={LARGE_ID!r}\ndigest={digest!r}\n" + """
import json, os, sys
from pathlib import Path
from types import SimpleNamespace
target = Path(os.environ["ASR_TASK_DIRECTORY"]) / "output"
if sys.argv[2] == "run":
    assert sys.argv[-3:] == ["--qwen", "-l", "zh"]
    settings = dict(backend="mlx", language="Chinese", window_policy="fixed_nonoverlapping",
                    window_seconds=60, temperature=0)
    target.parent.mkdir()
    target.write_text(json.dumps(dict(duration=1, source={"sha256": digest}, text="你好", model=model,
        settings=settings, decoding_settings=settings, speakers_available=False,
        paragraphs=[dict(id=0, start_ms=0, end_ms=1000, text="你好")],
        windows=[dict(start=0, end=1, samples=16000, result={"text": "你好"})])))
    print(json.dumps(dict(id="a"*32, state="succeeded")))
else:
    assert sys.argv[2] == "result"
    print(target.read_text())
""")
            binary.chmod(0o700)
            pipeline = FilePipeline(Variant("current", pipeline="transcription"), binary)
            with patch.object(evaluate, "CACHE", root), patch(
                "lab.validation.provenance.memory_pressure_level", return_value=1):
                rows = pipeline.run("test-dev", root / "out")
            result = compare({"pipeline": [rows]})["pipeline"]["metrics"]
            self.assertEqual(result["paragraph_cer"], 0)
            self.assertEqual(result["model"], LARGE_ID)
            self.assertGreater(result["seconds"]["p50"], 0)
