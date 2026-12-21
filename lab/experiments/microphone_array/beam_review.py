"""Build a read-only phrase review sheet, without treating strings as semantic scores."""

import argparse
import json
from pathlib import Path

from lab.experiments.microphone_array.beam_timing import joint
from lab.experiments.microphone_array.beam_transcript import assemble
from lab.experiments.microphone_array.spatial_meeting import RATE, reference
from lab.experiments.microphone_array.spatial_score import compact


def review(ref, groups, terms):
    mapping = joint(ref, groups)["mapping"]
    for word in ref["words"]:
        terms_here = [s for s in terms if compact(s) in compact(word["text"])]
        if not terms_here:
            continue
        owner = mapping.get(word["speaker"])
        candidates = [dict(direction=g["direction"], expected=g["direction"] == owner, text=g["text"],
                           start=g["spans"][0][0]/RATE, end=g["spans"][-1][1]/RATE)
                      for g in groups if any(word["start"] < b/RATE and word["end"] > a/RATE
                                              for a,b in g["spans"])]
        yield dict(terms=terms_here, reference=word, direction=owner, candidates=candidates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("key")
    parser.add_argument("terms", nargs="+")
    args = parser.parse_args()
    ref = reference(args.cache, args.key)
    data = assemble(args.folder)
    if ref["source_audio_sha256"] != data["source"] or not all(map(compact, args.terms)):
        parser.error("Unexpected source or empty phrase")
    for record in review(ref, data["groups"], args.terms):
        print(json.dumps(record, ensure_ascii=False))
