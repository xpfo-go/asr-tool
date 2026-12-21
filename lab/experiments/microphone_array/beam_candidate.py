"""Score one development candidate across two- and four-direction recordings."""

import argparse
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_align import digest
from lab.experiments.microphone_array.beam_combined import combine
from lab.experiments.microphone_array.beam_seek_tail import evaluate, stats
from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble, score
from lab.experiments.microphone_array.spatial_meeting import reference


def meeting(cache, folder, predictions, key, *, pause_ms=None):
    meta = assemble(folder)
    context = {2: (160, 160), 4: (80, 240)}[meta["directions"]]
    playback = evaluate(cache, folder, predictions, key)
    path = predictions/(folder.name+".jsonl")
    raw = list(map(json.loads, path.read_text().splitlines()))
    draft, fallback = combine(meta, raw, digest(folder/"decode.jsonl"), context_ms=context,
                              pause_ms=pause_ms)
    result = score(cache, key, draft)
    if (result["cp"] != json.loads((folder/"report.json").read_text())["cp"]
            or digest(path) != playback["log"]):
        raise ValueError("Different transcript or alignment")
    result["joint"] = joint(reference(cache, key), draft["groups"], audit_order=True)
    return dict(**result, context_ms=context, fallback=fallback, playback=playback, pause_ms=pause_ms)


def aggregate(reports):
    if not reports or len({r["id"] for r in reports}) != len(reports):
        raise ValueError("Missing or duplicate meeting")
    errors = sum(r["chronological"]["errors"] for r in reports)
    length = sum(r["chronological"]["length"] for r in reports)
    cp_errors = sum(r["cp"]["errors"] for r in reports)
    time = {k: sum(r["nonempty"][k] for r in reports)
            for k in ("missed_seconds", "false_alarm_seconds", "confusion_seconds",
                      "reference_speaker_seconds")}
    der = (time["missed_seconds"] + time["false_alarm_seconds"] + time["confusion_seconds"]
           ) / time["reference_speaker_seconds"]
    return dict(length=length, errors=errors, cer=errors/length, cp_cer=cp_errors/length,
                der=der, **time, timed=sum(r["joint"]["matching_in_interval"] for r in reports),
                seek=stats([row for r in reports for row in r["playback"]["rows"]]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "room", "predictions", "selected"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--original", nargs="+", required=True)
    parser.add_argument("--changed", nargs="+", required=True)
    parser.add_argument("--pause-ms", type=int, help="Split the four-direction selection at aligned pauses")
    args = parser.parse_args()
    original = [meeting(args.cache, args.room/(key+"-learned-full"), args.predictions, key)
                for key in args.original]
    changed = [meeting(args.cache, args.selected/key, args.selected, key, pause_ms=args.pause_ms)
               for key in args.changed]
    print(json.dumps(dict(original=aggregate(original), changed=aggregate(changed),
                          pooled=aggregate(original+changed), meetings=original+changed)))
