# macOS Dictation

> 历史资料。文中的路径和支持范围以当时为准，当前版本见 [3.0.0](../../releases/v3.0.0.md)。

Implement the user's approved two-stage dictation flow as a native menu-bar app.
ASR stays local. Optional user-configured remote text correction supersedes the
earlier all-local requirement for this application only. The file CLI remains
offline. Interpret dictation as transcription in the original language.

## Research

- WeChat Input macOS 2.0.0 explicitly documents holding Fn, live transcription
  into input fields, unlimited continuous dictation and mixed languages:
  https://z.weixin.qq.com/web/change-log/144
- macOS 2.2.0 documents filler removal, punctuation, paragraphs and expression
  cleanup: https://z.weixin.qq.com/web/change-log/152
- These notes do not disclose its internal ASR/LLM architecture or establish its
  exact no-focus clipboard behavior. Implement the user's requested behavior,
  not an unsupported claim of reproducing proprietary internals.

## Interaction

The user selected right Option, avoiding WeChat/system Fn conflicts. Hold starts
after a 150 ms chord-disambiguation delay and release always stops capture;
a short tap does not start a persistent recording. Option key combinations must
still work. A menu-bar command also starts
and stops capture. Model loading is visible and must never start a cancelled
recording later. No microphone capture occurs merely from launching the app.
Decode right Option from each flagsChanged event's NX_DEVICERALTKEYMASK, never
from a later global key-state snapshot. Preserve pending gestures across repeated
monitor installation requests with unchanged permissions, and run the hold timer
in common run-loop modes.

Use a nonactivating floating panel with live text, recording/finishing/copied
status, a stop control and copy action. Preserve the foreground app's focus.
The user's visual follow-up asks for a WeChat Input-like compact surface:
360-point width, 52-point empty height, content-driven expansion up to 176 points,
green voice/stop indicators, trailing symbol controls, and native light/dark
appearance. Keep technical status in settings or tooltips, not a persistent footer.
The launch window always appears when opening/reopening the app, including after
permission grants. Closing settings switches to accessory activation, removing
the Dock icon while keeping the app and its menu-bar waveform icon alive.
Showing settings restores regular activation. A persistent setting shows/hides
the top menu-bar icon immediately without stopping dictation. Give the status
item a stable autosave name and an initial position on the visible right side
of menu-bar hiders such as Hidden Bar; explicitly showing it resets that position.
Reopening the app restores the control window even when its icon is hidden.
Settings save automatically as fields and toggles change; no prepare, start or
done buttons appear in settings. Models prepare automatically on normal launch,
reusing cached assets and downloading missing ones before warming the engine.
Use one authorization entry point. On the first normal launch, request microphone
access and open the remaining system permission page in sequence; hide the entry
point once access is granted. Reuse an available local Apple Development signing
identity to keep the application's identity stable between builds. Legacy TCC
entries pinned to a previous binary's cdhash must be replaced through System
Settings; an enabled toggle alone is not evidence of effective authorization.
Terminology changes apply when the next dictation starts. Reinstall global event
monitors when Accessibility trust changes. The application icon is a simple green
tile with the native white waveform symbol, generated at all required icon sizes.
Hiding both icons and closing settings must keep the engine and global monitors
alive. On close, hide the application, reinstall the monitors and restart an
unexpectedly stopped idle engine without starting capture. Show missing
Accessibility or microphone access in the main readiness status; engine readiness
alone does not mean background dictation is available. Refresh permission state
on workspace activation changes as well as the periodic check.
When Accessibility permits a verifiable editable text range, insert ASR text
there and update only the app's own range. Keep the text panel hidden during
capture, correction and completion while attached to that input. During actual
capture show only a 38-point microphone indicator that ignores mouse events and
does not take focus. Hide it immediately when capture stops. Show the text panel only
when no writable input is available or insertion fails for a technical reason.
Manual editing must not turn a direct-input session into floating dictation.
Validate focus, selection and document
content before every replacement. Resolve the focused application through
Accessibility before falling back to the workspace's activation snapshot.
Some apps report their composer group as focused. Search only within that
focused group or scroll area, bounded to four levels and 64 nodes. Use the unique
editable text child or the uniquely focused text child; do not choose among
ambiguous fields or search an entire window. Exclude secure and disabled inputs.
For web editors, confirm the asynchronously applied AX selection before posting
marked Unicode input events to the target process. Confirm the resulting text
and caret before accepting the write, and coalesce newer revisions while a write
is pending. Ignore our marked events in the manual-edit monitor. Connect sentences
with spaces in web inputs; never post Return or Tab. Wait for the final insertion
to settle before finishing the session. Do not replace the entire AXValue.
Treat a web editor's single placeholder newline at a collapsed zero caret as an
empty document, so its disappearance on the first character does not detach the
input. Preserve real newlines in existing text and nonempty selections.
If the user edits, deletes, moves the caret or changes focus, stop capture,
detach and seal this session, cancel pending corrections, and hide both panels.
Preserve the user's changes without refilling text, opening a text panel or
automatically copying the discarded transcript. This also applies after key
release while local review or network correction is pending. Late events cannot
reopen the panel or restore deleted words. A new hold starts a fresh session. Never
send blind deletion keystrokes, modify secure fields or send messages.

Stop closes the microphone immediately, drains local review, then gives pending
text correction a bounded completion period. Copy the final transcript once only
for floating dictation; a successful direct insertion leaves the clipboard alone.
Never copy an empty result or replace the clipboard with a late response
from a previous recording. Text stays in memory until the next recording/quit;
there is no persistent transcript history by default.

## Architecture

Prefer AppKit + a bundled C++ engine helper over Electron (unnecessary browser
runtime) or InputMethodKit (system input-source setup). Reuse the existing
streaming recognizer and local review queue. Keep the expensive local review
model warm across sessions; prepare the next stream while idle. A small stdin
command protocol controls start/stop/quit, and stdout carries versioned JSONL
events. A developer replay option uses a local recording without the microphone.

Swift owns presentation, accessibility, shortcut gestures, clipboard, settings
and remote text correction. Shared pure Swift state tracks each utterance and
its source revision. Late/duplicate ASR events and stale network corrections
cannot overwrite a newer source or another recording. LLM requests begin at an
ASR endpoint; changed local-review text invalidates and refreshes the request.

The user subsequently requested automatic import of Codex's service URL and API
key, with `gpt-5.6-luna` as the default model. Parse TOML with TOMLDecoder; read
the selected provider and auth.json or its declared environment variable. Never
repurpose ChatGPT session tokens as API keys. Do not copy credentials elsewhere.
Settings expose the service host, model, enable switch, terminology and a
connection test. Keys never enter defaults, logs or Git. Use HTTPS (HTTP only on loopback for developer
tests), bounded context/output, timeouts and no credential-forwarding redirects.
Only dictation text and the terminology are transmitted, never audio, unrelated
field contents or clipboard contents. No configuration means no LLM request.
Failed correction retains the local result automatically.

## File Transcription

The user's follow-up distinguishes file processing from live dictation. Finish
the entire existing local ASR/diarization pass first. When configured, send ordered
paragraph batches of roughly 4,500 characters for one light proofreading pass:
obvious recognition errors, fillers and punctuation only. Do not summarize or
restructure the meeting. Keep speaker IDs and timestamps outside the editable
LLM fields; require the exact same paragraph IDs/order in the response. Reject
large rewrites and changes to numeric/negation evidence, preserving that original
paragraph. Failed batches retain local text. This is an app-layer optional step;
the existing CLI remains unchanged. Save a new adjacent .asr.txt without replacing
an existing transcript. No background upload starts merely by opening the app.

## Validation

Test gesture/chord states, UTF-16 insertion boundaries, manual-edit detachment,
ASR revisions, session isolation, network failures and prompt/response parsing.
Exercise the existing ASR with public audio replay, not a live microphone.
Build and sign a local .app bundle, inspect native panel/settings renders, and
run all existing CTest tests. Report OS permission limitations honestly; broad
cross-application insertion compatibility requires actual Accessibility access.
Do not claim live network-provider validation without user-configured credentials.
Include native event regression tests for queued right Option taps, holds,
left/right modifier separation and ordinary key combinations. A developer-only
--check-shortcut mode counts global shortcut events while invisible, without
starting an engine or microphone, for verification under the installed app's
actual macOS identity.
Replay diagnostics record whether the input attached, whether the panel ever
appeared and why insertion detached, without including the surrounding document.
Verify in-place corrections preserve surrounding text and keep the panel hidden.
Reproduce the composer-group case against the previous implementation, then
verify direct insertion, in-place correction, microphone indicator visibility
and the absence of a text panel during public-audio replay.
The installed app's --replay-shortcut mode waits for actual global key events
and paces public audio in real time, including STOP handling before EOF. Cover
an actual mouse-focused Codex composer: its empty AXValue includes placeholder
decoration text, which must only be normalized when that subtree is present
and no real text is exposed. Verify continuous writes, final text, unchanged
clipboard, surrounding drafts, selected text, caret/focus protection, hidden
menu-bar operation and repeated sessions in one background process. Do not
treat direct AXValue writes or label equality as proof of editor compatibility.
