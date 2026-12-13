# Automatic Video Editor — Master Architecture

## 1. Project Overview

### 1.1 Purpose

The Automatic Video Editor is a local-first desktop application that analyzes long-form video and automatically identifies, scores, clips, edits, and exports interesting moments.

The system should minimize manual editing while retaining human review as an optional step.

The intended workflow is:

```text
Import Video
    ↓
Media Inspection
    ↓
Audio / Video Processing
    ↓
Transcription
    ↓
Scene / Event Detection
    ↓
Moment Segmentation
    ↓
Candidate Scoring
    ↓
Clip Generation
    ↓
Automated Editing
    ↓
Preview / Review
    ↓
Export
```

### 1.2 Primary Design Goal

The application should answer:

> "Given this long video, what parts are worth turning into clips, and can you turn them into finished videos automatically?"

### 1.3 Initial Target Use Cases

The architecture should support several content types without building separate applications:

* Gaming recordings
* Podcasts
* Interviews
* Commentary
* YouTube videos
* Streaming/VOD recordings
* Tutorials
* Reaction videos
* General recordings

The first implementation should focus on **general-purpose highlight detection**, while the architecture leaves room for specialized detection profiles.

---

# 2. Product Principles

## 2.1 Local First

The default architecture should process media locally.

Benefits:

* No mandatory API keys
* No upload requirements
* Better privacy
* No recurring AI processing costs
* Works offline after dependencies/models are installed
* Large videos do not need to leave the user's machine

Cloud processing can be added later as an optional backend.

## 2.2 Pipeline-Based Architecture

Video processing should not be one giant AI operation.

Instead:

```text
Video
 ↓
Media Metadata
 ↓
Audio Extraction
 ↓
Transcription
 ↓
Scene Detection
 ↓
Audio Analysis
 ↓
Semantic Analysis
 ↓
Candidate Generation
 ↓
Candidate Scoring
 ↓
Editing
 ↓
Export
```

Each stage should be independently testable and replaceable.

## 2.3 AI-Assisted, Not AI-Dependent

Traditional deterministic processing should handle as much as possible.

Examples:

* FFmpeg → media processing
* Whisper → transcription
* VAD → speech detection
* Scene detection → scene boundaries
* Audio analysis → volume/energy
* Computer vision → optional visual events

The LLM should primarily handle **semantic reasoning** rather than basic media manipulation.

## 2.4 Non-Destructive Processing

The original media should never be modified.

All generated assets should exist separately:

```text
source/
working/
analysis/
clips/
exports/
```

---

# 3. Proposed Technology Stack

## 3.1 Desktop Shell

### Electron

Responsibilities:

* Application window
* Native filesystem access
* Process management
* Desktop integration
* Communication with backend
* File selection dialogs
* Application lifecycle

---

# 4. Frontend

## React

UI framework.

## TypeScript

Required for the frontend.

Benefits:

* Strong typing
* Better API contracts
* Easier maintenance
* Safer state management

## Vite

Development/build tooling.

## Recommended UI Architecture

```text
React
 ├── App Shell
 ├── Dashboard
 ├── Projects
 ├── Import
 ├── Processing
 ├── Analysis
 ├── Clip Browser
 ├── Clip Editor
 ├── Export
 └── Settings
```

---

# 5. Backend

## Python

Python should handle the media/AI processing pipeline.

## FastAPI

Responsibilities:

* Project API
* Video import API
* Processing jobs
* Analysis state
* Candidate clips
* Export operations
* Settings
* Pipeline orchestration

The backend should be a local service launched by Electron.

Example:

```text
Electron
   │
   ├── React
   │
   └── FastAPI
          │
          ├── SQLite
          ├── FFmpeg
          ├── Whisper
          ├── OpenCV
          ├── Scene Detection
          └── Local LLM
```

---

# 6. Database

## SQLite

SQLite is the initial database.

No external database server should be required.

Possible future migration path:

```text
SQLite
   ↓
PostgreSQL
```

if the application eventually becomes a server/cloud product.

## ORM

SQLAlchemy 2.x.

## Database Responsibilities

SQLite stores:

* Projects
* Source videos
* Media metadata
* Processing jobs
* Transcripts
* Transcript segments
* Scenes
* Events
* Candidate moments
* Clip definitions
* Editing operations
* Exports
* Application settings

Large binary files should NOT be stored in SQLite.

The database stores paths/references.

---

# 7. Media Processing

## FFmpeg

FFmpeg is the core media engine.

Responsibilities:

* Video metadata
* Audio extraction
* Video cutting
* Encoding
* Resizing
* Aspect ratio conversion
* Audio normalization
* Caption rendering
* Thumbnail generation
* Preview generation
* Final export

The application should invoke FFmpeg through a controlled service rather than scattering shell commands throughout the codebase.

---

# 8. Speech Recognition

## Whisper

Primary transcription engine.

Potential implementation:

* faster-whisper
* Whisper.cpp
* another local Whisper implementation

The abstraction should be:

```python
TranscriptionProvider
```

rather than directly coupling the entire application to one implementation.

Future providers could include:

```text
Whisper
faster-whisper
Whisper.cpp
Cloud transcription
```

---

# 9. Voice Activity Detection

VAD should identify:

* Speech
* Silence
* Long pauses
* Potential dead air

This information can contribute to candidate scoring and automatic trimming.

---

# 10. Scene Detection

Scene detection should identify visual boundaries.

Possible technologies:

* PySceneDetect
* OpenCV
* Custom frame-difference analysis

Scene boundaries can help determine natural clip boundaries.

---

# 11. Audio Analysis

Audio analysis should produce measurable features.

Examples:

```text
volume
RMS energy
peak volume
speech density
silence duration
laughter indicators
sudden audio spikes
```

These features should become normalized events.

Example:

```json
{
  "type": "audio_energy_spike",
  "timestamp": 812.43,
  "strength": 0.91
}
```

---

# 12. Computer Vision

Computer vision should initially be optional.

Potential capabilities:

* Scene changes
* Face detection
* Person detection
* Screen/game detection
* Visual activity
* Camera movement
* Motion intensity

The system should not require expensive vision models for the MVP.

---

# 13. Local LLM

The LLM should analyze structured information rather than raw video whenever possible.

Example input:

```text
Video:
Gaming Session

00:13:42
Player:
"I thought this was impossible..."

00:13:49
Audio energy: HIGH

00:13:51
Player:
"NO WAY!"

00:13:54
Game state:
Victory screen
```

The LLM can classify this as a potential highlight.

Potential local inference providers:

```text
Ollama
llama.cpp
Local model server
```

The application should expose an abstraction:

```python
LLMProvider
```

so the model can be replaced.

---

# 14. AI Analysis Architecture

AI analysis should be divided into multiple responsibilities.

## 14.1 Segment Analyzer

Analyzes transcript/video segments.

## 14.2 Event Detector

Identifies meaningful events.

Examples:

```text
reaction
joke
punchline
surprise
argument
important_statement
victory
failure
reveal
emotional_moment
high_energy
```

## 14.3 Candidate Generator

Combines events into potential clips.

## 14.4 Candidate Scorer

Assigns a score.

Example:

```text
semantic_score: 0.88
audio_score: 0.79
visual_score: 0.91
context_score: 0.83
standalone_score: 0.90

overall_score: 0.86
```

## 14.4.1 Content Profiles (Phase 13)

Each video carries a content profile (`general`, `gaming`, `podcast`,
`commentary`) selected independently of its editing profile. A content profile
specializes *highlight detection*:

* **Prompt guidance** — the LLM is told what counts as a highlight for this
  kind of source (kills, clutches and fails for gaming; strong opinions,
  stories and jokes for podcasts; claims and controversial moments for
  commentary; broad semantic scoring for general).
* **A deterministic keyword lexicon** — profile words in the transcript both
  boost the semantic score of an accepted window and can surface a window on
  their own when the LLM is unavailable or rejects it. Keyword-derived
  candidates are labelled with the profile category.

The profile catalog lives in `backend/app/analysis/content_profiles.py`; the
selection is stored on `videos.content_profile` and updated through
`PUT /api/videos/{id}/content-profile`.

## 14.4.2 Multimodal Analysis (Phase 16.1)

Candidate windows already carry transcript, audio events, and scene
context. Phase 16.1 adds the visual modality: when an LLM will judge a
window, a mid-window frame is sampled (cached under
`media/candidate-thumbs/<video>/window-<start>ms.jpg`) and described by
the configured vision provider via `describe_frame()`, then included in
the prompt as a `Frame (mid-window):` section. The OpenCV provider
computes deterministic frame statistics (brightness, contrast, edge
density, Haar face count); the synthetic provider returns a fixed
description for tests. The opt-in `vlm` provider
(`LONGVID_VISION_PROVIDER=vlm`, `LONGVID_VLM_MODEL=llava`) sends the
sampled frame to a local Ollama vision model and returns a semantic
reading of the scene (“person celebrating at a desk”) — one frame per
window, not per-frame analysis. Everything degrades gracefully: no
vision provider, a sampling failure, or `LONGVID_MULTIMODAL_ENABLED=false`
falls back to the text-only prompt. The VLM provider does not track
subjects (that stays OpenCV/synthetic); reframing falls back to static.

## 14.4.3 Long-Context Understanding (Phase 16.2)

Windows are no longer judged in isolation. Before judging,
`app/analysis/narrative_arc.enrich_windows` attaches whole-video context
to each window: its relative position through the video, the video's top
transcript topics (frequency-ranked, stopword-filtered), and snippets of
the neighbouring windows. The prompt gains a `Video context:` section,
so the judge can tell setup from payoff and avoid endorsing clips that
only make sense with missing context. All signals are deterministic and
computed from data the pipeline already has.

## 14.4.4 Narrative Detection (Phase 16.3)

Each window also gets a narrative role (`setup` / `payoff` / `reaction` /
`neutral`), classified deterministically in `app/analysis/narrative.py`:
reveal wording marks payoffs, audio-spike events mark reactions, and
setup wording early in the video marks setups. Roles are grouped into
narrative units (setup opens, build-up and reactions attach, payoff
closes). When a highlight falls inside a *complete* unit (setup +
payoff), its candidate range is extended to the unit's bounds — so clips
carry their full story — capped at `candidate_max_seconds`, with the
reason recorded on the candidate. Incomplete units never widen a clip.
Roles appear in the prompt's Video context section.

## 14.4.5 Timeline Editor (Phase 17.1)

Each clip card carries a lightweight timeline: the clip's range over the
source duration with draggable handles and range inputs. Saving goes
through `PATCH /clips/{id}` with `start_seconds`/`end_seconds`, which
validates and clamps the range to the source duration and the profile's
duration cap, marks the clip pending (re-render is queued automatically),
and drops the time-derived editing-plan sections (zoom pulses, pacing,
hook, trim, caption cues) that were computed for the old range while
recomputing framing for the new one. Range edits also record an
`edited` feedback event.

Manual overrides (Phase 17.2) ride the same PATCH: `captions`, `zoom`,
`pacing`, `audio_normalization`, and `aspect_ratio` are applied only
when provided. The backend builds an effective profile from the clip's
profile plus the provided values and regenerates just those plan
sections for the current range — caption sidecars are rewritten or
removed, zoom pulses recomputed from audio-spike events, pacing and
framing recomputed — while untouched AI decisions (trim, hook, other
sections) are preserved exactly. Flipped overrides mark the clip
pending, queue a re-render, and record `edited` feedback; no-op
overrides change nothing.

## 14.4.6 AI Re-edit (Phase 17.3)

`POST /clips/{id}/re-edit` accepts a free-text request ("make it faster",
"remove the dead space", "more TikTok-style", "shorten the setup"). The
pure parser in `app/editing/reedit.py` maps it deterministically to a
structured suggestion (profile switch, aspect, captions/zoom/audio
toggles, pacing style, start/end tightening); the service builds an
effective profile from it, optionally tightens the range by a bounded
fraction, and regenerates the treatment sections for the result —
preserving trim/hook when the range is untouched. Flipped results are
marked pending, re-rendered, recorded as `edited` feedback, and reported
back with the matched/applied labels; unrecognized requests are rejected
with examples. Deterministic-by-design: no network call is needed to
re-edit, and the same suggestion shape is where an LLM parser would plug
in later.

## 14.5 Editor Planner
Determines:

* Start time
* End time
* Crop
* Aspect ratio
* Captions
* Zooms
* Transitions
* Audio treatment

---

# 15. Candidate Clip Model

A candidate clip should be represented independently from the exported file.

Example:

```json
{
  "source_video_id": 42,
  "start_time": 813.2,
  "end_time": 851.8,
  "score": 0.91,
  "reason": "High-energy reaction followed by successful completion",
  "events": [
    "high_energy",
    "reaction",
    "victory"
  ]
}
```

This allows the application to regenerate the clip using different editing settings.

---

# 16. Editing Profiles

The application should support reusable editing profiles.

Examples:

### YouTube Shorts

```text
9:16
<60 seconds
captions
speaker framing
moderate zoom
```

### TikTok

```text
9:16
fast pacing
captions
high-energy emphasis
```

### YouTube

```text
16:9
longer clips
minimal reframing
```

### Clean

```text
original aspect ratio
no captions
no effects
minimal processing
```

Implementations (Phase 10.1) live in `backend/app/editing/`. The catalog is
`clean`, `youtube`, `shorts`, `tiktok`; each profile carries an aspect ratio,
`captions`/`zoom`/`audio_normalization` flags, a pacing style, whether it uses
hook detection, and an optional
maximum duration (60s for the vertical profiles). A profile plus a clip range
resolves to a deterministic editing plan (`plan_version`, `profile`, `source`,
`start`, `end`, `aspect_ratio`, `captions`, `zoom`, `audio_normalization`) that
is snapshotted on the clip for reproducible exports. Applying the plan to pixels
(reframing, captions, audio, pacing) lands in later phases.

```http
GET /editing-profiles
```

Phase 10.2 adds automatic trimming (`backend/app/editing/trimming.py`): at clip
creation the padded candidate range is refined against the transcript and the
detected silence runs. A boundary that cuts a sentence is snapped to the
sentence's start/end when within `trim_sentence_tolerance_seconds`; a boundary
sitting in dead air is pulled to the speech edge, keeping only
`trim_pre_roll_seconds` / `trim_post_roll_seconds` of breathing room. The
decision is recorded in the plan's `trim` snapshot (`original_start`,
`original_end`, `sentence_start`, `sentence_end`, `silence_removed_seconds`) so
it stays reproducible.

Phase 10.3 adds captions (`backend/app/editing/captions.py`): transcript
segments overlapping a clip are re-based to the clip start and written as an
SRT sidecar and a styled ASS track (vertical profiles get a larger, higher
style). Clips whose profile requests captions burn the ASS track during
rendering via FFmpeg's `libass`, which forces a video re-encode. The plan marks
`captions` (and `caption_cue_count`); both tracks are downloadable.

```http
GET /clips/{id}/captions/srt
GET /clips/{id}/captions/ass
```

Phase 10.4 adds audio processing (`backend/app/editing/audio.py`): profiles with
`audio_normalization` get a deterministic FFmpeg filter chain — a gentle gate
(`agate`) keeps silence and the noise floor quiet, then EBU R128 loudness
normalization (`loudnorm`) delivers consistent, broadcast-safe levels. The
resolved parameters and the exact chain are snapshotted in the plan's `audio`
entry, and rendering re-encodes audio to AAC when a chain is present.

Phase 11.1/11.2 add aspect-ratio conversion and center cropping
(`backend/app/editing/framing.py`): a profile's target aspect ratio (`original`,
`16:9`, `9:16`, `1:1`) is resolved against the source resolution into a
deterministic center-crop + scale FFmpeg chain, with a mild zoom for
zoom-enabled profiles. It is a no-op when the profile keeps the source ratio or
the source already matches the target. The chain is snapshotted in the plan's
`framing` entry. Subject-tracking / dynamic reframing (roadmap 11.3) is future
work and plugs into the same stage.

Phase 11.3 adds smart reframing (`backend/app/editing/reframing.py` +
`backend/app/providers/vision/`): a `track_subjects` job runs a vision provider
(OpenCV Haar-cascade face detection by default; a deterministic synthetic
provider in tests) over the source and stores a normalized subject track on the
video. When a clip is created and a track overlaps its range, the crop size
comes from the static framing but the window *follows the subject*: the
positions are clamped to the frame, smoothed and decimated to a bounded set of
waypoints, and emitted as an FFmpeg `crop` expression over `t`. Without a track
(or when `smart_reframe_enabled` is false) reframing falls back to the static
center crop. The chain is snapshotted in the plan's `framing` entry
(`dynamic: true`, `keyframes`).

```http
POST /videos/{id}/process   { "type": "track_subjects" }
```

Phase 12.1 adds pacing (`backend/app/editing/pacing.py`). Each profile carries a
pacing *style* (`relaxed` / `standard` / `punchy`); `clean` and `youtube` remain
`relaxed`, `shorts` is `standard` and `tiktok` is `punchy`. At clip creation the
engine measures the clip's speech ratio, silence ratio and scene-change rate
from the transcript/silence/scene signals, then picks the internal dead-air runs
to remove (per-style minimum run length and breathing room; runs are taken from
the RMS silence detector, which is trusted over the often-contiguous ASR
segments; total removal is capped by `pacing_max_removed_ratio`).
The decision is snapshotted in the plan's `pacing` entry together with the
FFmpeg `select`/`setpts` (video) and `aselect`/`asetpts` (audio) filters that
remove those spans and compact the timeline at render time, after reframing,
zoom and captions have been applied.

Phase 12.2 adds dynamic zoom (`backend/app/editing/zoom.py`). For zoom-enabled
profiles (`shorts`, `tiktok`) the engine turns the analysis `audio_spike` events
inside the clip into short, centered punch-in pulses (a lead-in, hold and decay
around each emphasis moment; overlapping pulses are merged and the count is
capped). Because the clip is already framed to its target size, the effect is a
single FFmpeg `zoompan` filter whose per-frame zoom is a triangular expression
over the input frame count (`in / fps`); it is applied after reframing and before
captions so burned-in text is not magnified. The resolved pulses, target size,
fps and filter are snapshotted on the plan's `zoom_pulses` entry.

Phase 12.3 adds caption intelligence (`backend/app/editing/caption_emphasis.py`).
Before cues are serialised, long transcript segments are split at word boundaries
into short lines (`caption_max_words`) with their duration distributed
proportionally to character length — automatic caption timing that keeps words
in sync with the audio. Each line is then scored for its most important word(s)
(heuristics over a stopword list, word length, ALL-CAPS and digits; ties resolve
to first appearance, capped by `caption_emphasis_limit`) and those words are
wrapped in ASS override tags so they render larger and in an accent colour. The
resolved emphasis (style, count, words) is snapshotted on the plan's
`caption_emphasis` entry; SRT keeps the plain text.

Phase 12.4 adds hook detection (`backend/app/editing/hooks.py`). Hook-enabled
profiles (`shorts`, `tiktok`) score each sentence inside the clip — important
words (the caption keyword heuristics), proximity to an audio-spike emphasis
moment, and enough length to carry an idea — and pick the strongest one. If it
is not already at the opening, the clip start moves to that sentence's natural
boundary so the clip opens on the hook; the rest of the clip is the
context/payoff. The decision (hook text, span, skipped seconds, score, whether
it was applied) is snapshotted on the plan's `hook` entry.

---

# 17. Project Structure

Proposed repository:

```text
automatic-video-editor/
│
├── README.md
├── architecture.md
├── implementation-guide.md
├── roadmap.md
├── .gitignore
│
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   │
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       │
│       ├── components/
│       ├── pages/
│       │   ├── Dashboard.tsx
│       │   ├── Projects.tsx
│       │   ├── Project.tsx
│       │   ├── Import.tsx
│       │   ├── Processing.tsx
│       │   ├── Clips.tsx
│       │   ├── Editor.tsx
│       │   ├── Export.tsx
│       │   └── Settings.tsx
│       │
│       ├── services/
│       ├── hooks/
│       ├── context/
│       ├── types/
│       └── styles/
│
├── electron/
│   ├── main.js
│   ├── preload.js
│   └── ipc/
│
├── backend/
│   ├── requirements.txt
│   │
│   └── app/
│       ├── main.py
│       │
│       ├── api/
│       │   ├── projects.py
│       │   ├── videos.py
│       │   ├── processing.py
│       │   ├── analysis.py
│       │   ├── clips.py
│       │   ├── exports.py
│       │   └── settings.py
│       │
│       ├── models/
│       ├── schemas/
│       ├── services/
│       │
│       ├── pipeline/
│       │   ├── orchestrator.py
│       │   ├── ingest.py
│       │   ├── audio.py
│       │   ├── transcription.py
│       │   ├── scenes.py
│       │   ├── events.py
│       │   ├── candidates.py
│       │   ├── scoring.py
│       │   └── editing.py
│       │
│       ├── providers/
│       │   ├── transcription/
│       │   ├── llm/
│       │   ├── vision/
│       │   └── audio/
│       │
│       ├── workers/
│       ├── database/
│       └── utils/
│
├── data/
│   ├── projects/
│   ├── cache/
│   ├── models/
│   └── temp/
│
└── tests/
    ├── frontend/
    ├── backend/
    ├── pipeline/
    └── integration/
```

---

# 18. API Architecture

Base URL:

```text
http://127.0.0.1:<port>/api
```

## Projects

```http
GET    /projects
POST   /projects
GET    /projects/{id}
DELETE /projects/{id}
```

## Videos

```http
POST   /projects/{id}/videos
GET    /projects/{id}/videos
GET    /videos/{id}
DELETE /videos/{id}
```

## Processing

```http
POST /videos/{id}/process
GET  /jobs/{id}
POST /jobs/{id}/cancel
```

## Analysis

```http
GET /videos/{id}/transcript
GET /videos/{id}/scenes
GET /videos/{id}/events
GET /videos/{id}/candidates
GET /candidates/{id}/thumbnail
POST /videos/{id}/analyze
```

## Clips

```http
GET    /projects/{id}/clips
GET    /videos/{id}/clips
GET    /clips/{id}
GET    /clips/{id}/file
PATCH  /clips/{id}
DELETE /clips/{id}
POST   /videos/{id}/generate-clips
```

`POST /videos/{id}/generate-clips` creates clip definitions for a candidate
selection (`top5` | `top10` | `all` | `accepted`, or explicit `candidate_ids`)
and queues a `generate_clip` job that renders each to MP4 with FFmpeg. Clip
creation itself lives in `services/clips.create_clips_for_candidates`, shared
with automatic top clips.

## Automatic Top Clips (Phase 14.2)

A project may opt in (`auto_clips_enabled`, via `PATCH /projects/{id}`) with:

```text
auto_clip_count                  top N candidates (default 5)
auto_clip_max_duration_seconds   duration cap in seconds (default 60, null = no project cap)
auto_clip_profile                editing profile key (default "shorts": 9:16 + captions)
```

After a `generate_candidates` job completes, the worker selects the first N
score-ranked candidates that are not already clipped and fit the effective cap
(the stricter of the profile cap and the project cap), creates their clips, and
queues a `generate_clip` job. `POST /projects/{id}/auto-clips/apply` runs the
same selection on demand for videos that already have candidates (409 when
disabled). The roadmap example — "Top 5, under 60 seconds, 9:16, with
captions" — is exactly the defaults.

## Feedback Collection (Phase 15.1)

Explicit user decisions are appended to a `feedback_events` history
(`accepted` / `rejected` / `edited` / `exported`), recorded inside the
owning services: candidate status transitions, clip title edits (only when
the title actually changes), and export creation. Re-applying the same
candidate status and resetting to `pending` record nothing. Target ids
carry no foreign keys on purpose: the history must survive candidate
regeneration, which deletes candidate rows. Read via
`GET /projects/{id}/feedback` (optional `kind` filter, `limit`) and
`GET /projects/{id}/feedback/summary` (per-kind counts).

## Preference Model (Phase 15.2)

`GET /projects/{id}/preferences` distils the history into a per-project
preference profile, computed on demand (no stored state to drift):
feedback events are resolved to their candidate/clip rows and fed to the
pure `app/analysis/preferences.py`. Positive samples (accepted candidates
+ exported clips) yield a median and typical (p25–p75) duration range,
top categories, top editing profiles (exported + edited clips), accepted
vs rejected audio-score averages, and captions/zoom shares among exports.
Patterns are reported only with at least 3 positive samples; `confidence`
ramps with resolved-sample count (full at 20).

## Personalized Ranking (Phase 15.3)

Candidate generation and re-scoring blend the profile into the content
score: `final = base * (1 - w) + preference * w` with
`w = confidence * preference_max_weight` (default 0.35,
`LONGVID_PREFERENCE_MAX_WEIGHT`). The preference score combines duration
fit to the learned range (0.4), category affinity (0.35), and closeness
of the candidate's audio signal to the accepted average (0.25),
renormalized over available components. Without enough feedback the base
score is returned unchanged, so new projects rank exactly as before.
Preference failures are best-effort and never sink a scoring run.

## Exports

```http
GET  /export-presets
POST /clips/{id}/export
GET  /exports/{id}
GET  /exports/{id}/file
GET  /projects/{id}/exports
```

Export presets are a pure catalog (roadmap Phase 18): `youtube`, `youtube_shorts`,
`tiktok`, `instagram_reels` (H.264/AAC MP4) and `archive` (H.265 full-resolution).
`POST /clips/{id}/export` snapshots the preset settings, the clip's editing plan
and the application version onto an `Export` row and queues an `export` job that
transcodes the finished clip to the delivery file. The snapshot makes every
export reproducible and auditable (guide §24).

---

# 19. Processing Jobs

Long-running operations must not block HTTP requests.

Example:

```text
POST /videos/42/process
       ↓
job created
       ↓
202 Accepted
       ↓
background worker
       ↓
progress updates
```

Job states:

```text
queued
running
completed
failed
cancelled
```

Pipeline progress:

```text
0%   Ingest
10%  Audio extraction
25%  Transcription
40%  Scene detection
55%  Event detection
70%  Candidate generation
85%  Candidate scoring
100% Analysis complete
```

## Background Processing (Phase 14.3)

Processing must continue while the window is minimized or hidden.
In the Electron shell, closing the window hides it to the system tray
instead of quitting (the backend child process keeps running; only an
explicit tray **Quit LongVid** stops it), the renderer disables background
throttling so job polling continues, and the tray tooltip reports the
active job count from `GET /jobs/summary`
(`{queued, running, active}`).

On backend startup, `resume_pending_jobs()` makes the queue crash-safe:
jobs left `running` by a previous shutdown are reset to `queued` and every
pending job is resubmitted, so watched-folder imports and manual work
survive restarts without user intervention.

## Performance & Reliability (Phase 19)

* **Provider caching** — transcription/vision/LLM factories cache one
  instance per configuration, so the Whisper model loads once per process
  (not per job) and the OpenCV Haar cascade is built once per provider.
* **Job runtime guard** — recovery fails jobs that had already run past
  `LONGVID_JOB_MAX_RUNTIME_SECONDS` (default 4h) instead of requeueing
  them, so a poison job cannot crash-loop the queue.
* **Health diagnostics** — `GET /health` also reports ffmpeg/ffprobe
  availability; status is `degraded` when the DB or either tool is down.
* **Storage accounting & cleanup** — `GET /projects/{id}/storage` reports
  workspace bytes by category; `POST /projects/{id}/cleanup` deletes
  orphaned renders/exports/captions/thumbnails and the regenerable
  window-frame cache while always keeping referenced files.
* **Local GPU utilization** — Whisper device defaults to `auto`
  (`app/services/devices.py`): CUDA + float16 when CTranslate2 sees a GPU,
  else CPU + int8, with graceful fallback for explicit-CUDA requests.
  Ollama LLM/VLM calls accept `LONGVID_OLLAMA_NUM_GPU` layer offloading.
  Clip re-encodes use `LONGVID_FFMPEG_ENCODER=auto` (probes
  nvenc/qsv/amf in the local ffmpeg build, else libx264) with an automatic
  libx264 retry when a hardware encoder fails. A remote GPU worker node
  stays deferred (Phase 21) — it needs reachable networking the local app
  intentionally avoids.

## Packaging & Polish (Phase 20)

The shipped app is an **electron-builder** package containing the renderer
build plus the Python backend frozen as a single executable by
**PyInstaller** (`backend/launcher.py`, `npm run package:backend`). When
packaged, the Electron main process spawns `resources/backend/longvid-backend`
(`.exe` on Windows) instead of a system interpreter, points
`LONGVID_DATA_DIR` at the OS app-data folder, enables the backend's web
mode against `resources/frontend/dist`, and loads the UI from the backend
over `http://127.0.0.1` — the Vite build's absolute `/assets` paths cannot
resolve under `file://` (that produced a blank window in early packaged
builds). Optional engines (faster-whisper, OpenCV) are included in the
freeze only when installed in the build venv.

Polish shipped with packaging: a real Settings page backed by
`GET /settings` (effective env-driven configuration, no secrets), FFmpeg/
FFprobe availability on the Dashboard, drag-and-drop video import via the
preload `webUtils` bridge, and a global React error boundary.

Web mode (Phase 20 follow-up): with `LONGVID_WEB_ENABLED=true` (or an
explicit `LONGVID_WEB_DIST_DIR`), the backend serves the built frontend
same-origin — assets statically, client routes via SPA fallback — and
injects a `longvid-api-base` meta marker the frontend uses to resolve
same-origin API URLs on any port/host. API routes keep precedence and
unknown `/api/*` paths still 404 as JSON. There is no auth in web mode;
the bind address remains the trust boundary (loopback by default).

---

# 20. Real-Time Progress

The UI should receive job progress through:

* WebSocket, or
* Server-Sent Events

Initial implementation may use polling.

Recommended eventual architecture:

```text
FastAPI
   │
   └── WebSocket
          ↓
       React UI
```

---

# 21. File Organization

A project should have an isolated workspace.

```text
project/
│
├── source/
│   └── original.mp4
│
├── media/
│   ├── audio.wav
│   ├── thumbnails/
│   ├── previews/
│   └── candidate-thumbs/
│
├── analysis/
│   ├── transcript.json
│   ├── scenes.json
│   ├── events.json
│   └── candidates.json
│
├── clips/
│   ├── generated/
│   └── previews/
│
└── exports/
    ├── shorts/
    └── youtube/
```

---

# 22. Database Entities

Initial entities:

```text
Project
Video
MediaAsset
ProcessingJob
Transcript
TranscriptSegment
Scene
Event
ClipCandidate
Clip
EditProfile
Export
```

Relationships:

```text
Project
 └── Videos
      ├── ProcessingJobs
      ├── Transcript
      ├── Scenes
      ├── Events
      └── ClipCandidates
             ↓
           Clips
             ↓
          Exports
```

---

# 23. Security / Safety

Because the application executes FFmpeg and potentially other external processes:

* Never directly execute arbitrary user input as shell commands.
* Use subprocess argument arrays rather than shell strings.
* Validate file paths.
* Restrict generated paths to application/project directories where possible.
* Sanitize filenames.
* Never pass raw LLM output directly to a shell.
* Keep local API bound to `127.0.0.1`.
* Validate all API inputs.

---

# 24. Observability

Every processing pipeline should generate logs.

Example:

```text
2026-08-28 13:42:01 INFO  Processing video 42
2026-08-28 13:42:02 INFO  Duration: 01:47:32
2026-08-28 13:42:18 INFO  Transcription complete
2026-08-28 13:42:24 INFO  Detected 147 scenes
2026-08-28 13:42:31 INFO  Detected 83 events
2026-08-28 13:42:37 INFO  Generated 31 candidates
2026-08-28 13:42:40 INFO  Selected top 12 candidates
```

---

# 25. Architecture Evolution

The system should eventually support:

```text
MVP
 ↓
Better AI scoring
 ↓
Specialized content profiles
 ↓
Automatic editing
 ↓
Batch processing
 ↓
Background processing
 ↓
Cloud processing (optional)
 ↓
Multi-user/server mode (optional)
```

The MVP should NOT attempt to implement every AI capability.

---

# 26. Core Architectural Rule

The most important architectural boundary is:

```text
MEDIA PROCESSING ≠ AI REASONING
```

FFmpeg should edit the video.

AI should determine **what should be edited and why**.

This separation allows both sides to improve independently.
