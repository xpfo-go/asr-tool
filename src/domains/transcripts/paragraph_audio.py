"""Shared validation and exact audio intervals for CLI and MCP paragraph playback."""

import hashlib
import math


SAMPLE_RATE = 16000


def fingerprint(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def paragraph_reference(document, paragraph_id, *, include_context=False, fact_index=None):
    if not isinstance(document, dict):
        raise ValueError("Expected a transcript JSON object")
    source = document.get("source")
    digest = source.get("sha256") if isinstance(source, dict) else None
    if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Transcript has no valid original recording fingerprint")
    paragraphs = document.get("paragraphs")
    if not isinstance(paragraphs, list):
        raise ValueError("Transcript has no paragraphs")
    matches = [p for p in paragraphs if isinstance(p, dict) and
               type(p.get("id")) is int and p["id"] == paragraph_id]
    if len(matches) != 1:
        raise ValueError("Expected one paragraph with the supplied ID")
    start, end = matches[0].get("start_ms"), matches[0].get("end_ms")
    duration = document.get("duration")
    if (type(start) is not int or type(end) is not int or
            type(duration) not in (int, float) or not math.isfinite(duration * 1000) or
            not 0 <= start < end <= math.floor(duration * 1000 + 0.5)):
        raise ValueError("Paragraph audio interval is invalid")
    offset = source.get("audio_start_ms", 0)
    if type(offset) is not int or not 0 <= offset <= start:
        raise ValueError("Invalid recording clock")
    if fact_index is not None:
        checks = matches[0].get("fact_checks")
        if (include_context or type(fact_index) is not int or not isinstance(checks, list)
                or not 0 <= fact_index < len(checks) or not isinstance(checks[fact_index], dict)):
            raise ValueError("Expected a valid fact index without extra context")
        clip = checks[fact_index].get("clip")
        if not isinstance(clip, dict):
            raise ValueError("No fact clip available. Omit the fact index to hear the paragraph.")
        a, b = clip.get("start_ms"), clip.get("end_ms")
        if (type(a) is not int or type(b) is not int or not offset <= a < b <= math.floor(duration * 1000 + 0.5)
                or b-a > 20000 or a >= end or b <= start):
            raise ValueError("Fact audio interval is invalid")
        start, end = a, b
    elif include_context:
        start = max(offset, start - 1500)
        end = min(math.floor(duration * 1000 + 0.5), end + 1500)
    return digest, offset, start, end


def mp3_encoder_delay(metadata, track):
    """Only discount the exact leading samples the MP3 decoder discards."""
    if metadata.get("format", {}).get("format_name") != "mp3" or track.get("codec_name") != "mp3":
        return False
    try:
        packet = metadata["packets"][0]
        rate = int(track["sample_rate"])
        skip, = (item["skip_samples"] for item in packet["side_data_list"]
                 if item["side_data_type"] == "Skip Samples")
        return (rate > 0 and type(skip) is int and skip > 0 and float(packet["pts_time"]) == 0
                and all(abs(float(info["start_time"]) * rate - skip) < 0.5
                        for info in (track, metadata["format"])))
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def truncated_gapless_mp3(metadata, decoded_seconds):
    """Check for a missing tail only when an MP3 signals its encoder delay."""
    track = metadata["streams"][0]
    if "duration" not in track or not mp3_encoder_delay(metadata, track):
        return False
    # LAME encodes end padding in 12 bits. Allow its entire range plus
    # the independently verified leading skip and millisecond rounding.
    longest_trim = float(track["start_time"]) + 4095 / int(track["sample_rate"]) + .001
    return float(track["duration"]) - decoded_seconds > longest_trim


def probe_command(recording):
    return [
        "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-select_streams", "a",
        "-read_intervals", "%+#1", "-show_entries",
        "stream=codec_name,sample_rate,channels,start_time,duration:format=format_name,start_time,duration:"
        "packet=pts_time:packet_side_data=side_data_type,skip_samples", "-of", "json", str(recording),
    ]


def audio_start_ms(metadata):
    """Return the first decoded sample's position on the presentation clock."""
    tracks = metadata.get("streams", [])
    if len(tracks) != 1:
        raise ValueError("Expected exactly one audio track")
    track = tracks[0]
    container = metadata.get("format", {})
    if mp3_encoder_delay(metadata, track):
        return 0
    start = float(track.get("start_time", 0))
    if abs(float(container.get("start_time", 0))) < .001:
        if abs(start) < .001:
            return 0
        # A leading empty MP4 edit delays the first AAC packet. A priming
        # packet with skip samples, or a shifted container, is a different clock.
        if (start > 0 and track.get("codec_name") == "aac"
                and "mp4" in container.get("format_name", "").split(",")
                and "start_time" in container and metadata.get("packets")):
            first = metadata["packets"][0]
            if (abs(float(first.get("pts_time", -1)) - start) < .0005
                    and not any(s.get("skip_samples") for s in first.get("side_data_list", []))
                    and 0 < float(track.get("duration", 0))
                    and start + float(track["duration"]) <= float(container.get("duration", 0)) + .001):
                return math.floor(start * 1000 + .5)
    raise ValueError("Expected an audio track with a zero-based timeline or a verified MP4 edit")


def verify_audio_track(metadata, offset, duration):
    if audio_start_ms(metadata) != offset:
        raise ValueError("Recording and transcript use different audio timelines")
    track = metadata["streams"][0]
    if offset and abs(duration * 1000 - offset - float(track["duration"]) * 1000) > 1:
        raise ValueError("Recording duration does not match the transcript")
    return track


def decode_command(recording, track, start, end):
    # Seeking into compressed packets can discard decoder state. Resampling
    # only the selected interval can also change its first and last samples.
    if (track.get("codec_name") == "pcm_s16le" and track.get("channels") == 1
            and track.get("sample_rate") == str(SAMPLE_RATE)):
        interval = ["-ss", f"{start / 1000:.3f}", "-i", str(recording),
                    "-t", f"{(end - start) / 1000:.3f}"]
    else:
        first, last = start * SAMPLE_RATE // 1000, end * SAMPLE_RATE // 1000
        interval = ["-i", str(recording), "-af",
                    f"aformat=sample_rates={SAMPLE_RATE}:channel_layouts=mono:sample_fmts=s16,"
                    f"atrim=start_sample={first}:end_sample={last},asetpts=PTS-STARTPTS"]
    return ["ffmpeg", "-nostdin", "-n", "-v", "error", "-protocol_whitelist", "file,pipe",
            *interval, "-map", "0:a:0", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le"]


def check_frames(frames, start, end):
    expected = (end - start) * SAMPLE_RATE // 1000
    # The published timestamp grid has millisecond precision.
    if frames == 0 or abs(frames - expected) > SAMPLE_RATE // 1000:
        raise ValueError("The recording does not cover the requested interval")
