# 10-Minute Defense Script

AI-Enhanced Autonomous Wheelchair — VLM Scene Understanding & Semantic
Indoor Navigation Using ROS2. Written to match `thesis_presentation.pptx`
(24 slides) at a natural speaking pace (~150 wpm). Target total: ~10:00.
Per-slide time is a guide, not a hard rule — adjust live based on the room.

---

### Slide 1 — Title (0:00–0:15)

Good [morning/afternoon]. I'm Rahul Debnath, Roll 2010001, presenting my
thesis: "An AI-Enhanced Autonomous Wheelchair with Vision-Language-Based
Scene Understanding and Semantic Indoor Navigation Using ROS2," supervised
by Fariya Tabassum.

### Slide 2 — Presentation Outline (0:15–0:30)

Here's the roadmap: the problem and goal, related work and the gap it
leaves, my objectives, the methodology and architecture, results across
five evaluation areas, cost and sustainability, and finally limitations,
future work, and conclusion.

### Slide 3 — Introduction (0:30–1:25)

Powered wheelchairs restore independence, but joystick or switch control
assumes a level of strength, fine motor control, or sustained attention
that many users simply don't have. Existing autonomous wheelchairs try to
help by adding navigation — but they stop there: a fixed command
vocabulary, and no way to ask the chair about its surroundings or talk to
it conversationally. That's a real accessibility gap. At the same time,
on-device LLMs and VLMs have matured to the point where natural-language
and visual scene understanding are now practical on low-power edge
hardware.

So the problem I set out to solve is: build a wheelchair that is
simultaneously safe to navigate with, natural to talk to, and able to
describe what it sees — fully offline, with no cloud dependency.

My goal, in one sentence: give the wheelchair ears, eyes, a voice, and a
personality. Ears to hear commands, via on-device speech-to-text. Eyes to
see the room, via an on-device vision-language model. A voice to reply,
via text-to-speech. And a personality to talk with naturally, via the LLM
command router — all layered safely on top of a validated navigation
core.

### Slide 4 — Literature Review & Research Gap (1:25–2:05)

I compared six systems against five capabilities: navigation, conversational
AI, VLM scene understanding, a hard safety separation, and fully offline
operation. Cui et al. have strong navigation but only partial conversation
and no VLM. Bandara et al. and VoicePilot each cover one axis well but not
the others. NavigPT and Guide-LLM come closest, combining navigation and
conversation — Guide-LLM even has partial scene understanding — but neither
has an explicit safety separation, and neither runs fully offline. My own
published baseline, the 2025 ICCIT paper, has navigation, conversation,
safety separation, and offline operation — but no VLM. No prior system
combines all five. That's the gap this thesis closes.

### Slide 5 — Related Work: Cui et al. (2:05–2:25)

Cui, Shang, Yu, and Wang, published in Actuators 2024, fuse LIDAR and IMU
with multimodal input — gesture, voice, head posture — for wheelchair
mapping and assisted driving, achieving position error within 10
centimeters. Strong navigation accuracy, but no conversational LLM, no
scene understanding, and no explicit safety/AI separation.

### Slide 6 — Related Work: VoicePilot (2:25–2:45)

VoicePilot, from Padmanabha et al. at ACM UIST 2024, uses an LLM directly
as a speech interface for physically assistive robots, replacing rigid
command sets with natural dialogue. It's a good proof that natural
language can replace fixed vocabularies — but it's evaluated independently
of any validated navigation stack, has no scene understanding, and isn't
built for on-device, offline deployment.

### Slide 7 — Related Work: Guide-LLM (2:45–3:15)

Guide-LLM, Song et al., arXiv 2024, is the closest prior system: an
embodied LLM agent paired with a text-based topological map, for guiding
visually impaired users. It combines navigation and conversational
guidance in one agent. But its map is topological, not a SLAM-grounded
semantic map with destination validation; it has no VLM scene query; and
it wasn't built for a wheelchair's hard safety guarantees. So across
everything I reviewed, no system combines validated ROS2/Nav2 navigation,
a grammar-constrained, map-grounded LLM router, and an on-device VLM. That
combination is exactly what this thesis delivers.

### Slide 8 — Objectives (3:15–3:55)

Five objectives followed from that gap. One: design an indoor navigation
stack — ROS2, Nav2, the SMAC2D planner, Pure Pursuit control, sensor-fused
odometry — with semantic waypoints. Two: architect a strict safety/AI
separation, so no LLM or VLM ever has direct authority over motor
commands, and the hardware e-stop always works regardless of software
state. Three: implement a locally hosted, grammar-constrained command
router that turns voice or text into one of several intents — navigate,
stop, scene-query, chat. Four: integrate an on-device VLM so the
wheelchair can describe its surroundings in natural language. And five:
evaluate all of it — navigation accuracy, router accuracy and latency, and
VLM scene-understanding quality.

### Slide 9 — Methodology: Baseline Architecture (3:55–4:25)

This is the Phase 1 architecture, published in the 2025 ICCIT paper.
Text or voice input goes to a fine-tuned LLM that emits a fixed,
five-action command format — move-to, look-for-obstacle, avoid, speak,
follow — checked against a pre-defined coordinate map. Navigation itself
is a two-stage loop: the SMAC2D planner followed by Pure Pursuit tracking.
There's no camera input and no VLM at this stage — this is the validated
foundation I built on top of.

### Slide 10 — Methodology: Extended Architecture (4:25–5:10)

This is the Phase 2 architecture — what this thesis actually adds. Three
input modalities now feed the system: keyboard text, a USB camera through
a compression node, and a microphone through Whisper speech-to-text. All
three go into a Qwen2.5, 1.5-billion-parameter instruct model acting as
router, but now constrained by a formal grammar to emit one of six
intents — navigate, stop, VLM-query, teach-location, chat, or unknown —
with an explicit fail-safe: if no valid intent is detected, it loops back
and asks again rather than guessing. Navigation itself is now decomposed
into four explicit stages — path planning, path tracking, dynamic obstacle
avoidance, and arrival feedback. There's a dedicated path for VLM scene
queries, and a separate response-generation stage that turns the answer
into speech through TTS. That's the core contribution of this thesis in
one diagram.

### Slide 11 — System Architecture (5:10–5:50)

The safety architecture is the part I want to be very explicit about.
There are three separate process groups. The Navigation group is
safety-critical, running at 10 to 30 hertz — LIDAR, slam_toolbox, AMCL,
Nav2 — and it is the sole writer of the /cmd_vel topic, the only thing
that actually moves the wheelchair. The AI group — command router and VLM
node — is best-effort and event-driven, and critically, it has no write
access to /cmd_vel at all. And outside ROS2 entirely sits a hardware
e-stop, which cuts motor power directly and takes priority over
everything. This three-way separation is enforced by process and
topic-permission boundaries, not by convention or code discipline — and
every navigation goal is validated against a known semantic map before
it's ever dispatched.

### Slide 12 — Algorithms & Equations (5:50–6:15)

Three equations underpin the navigation stack. Differential-drive
kinematics convert the two wheel speeds into linear and angular velocity.
An EKF fuses sensor readings into a corrected pose estimate at every
step, combining a motion-model prediction with a measurement update.
And SMAC2D's global planner searches for the path minimizing distance
plus a weighted cost term, which is what keeps plans both short and
kinematically feasible.

### Slide 13 — Tools, Hardware & Implementation (6:15–6:45)

On the software side: ROS2 with Nav2, using SMAC2D as global planner and
Pure Pursuit for local control; Gazebo and RViz for simulation; Moondream
as the on-device VLM; Qwen2.5, 1.5B, running through llama.cpp with
GBNF-grammar-constrained JSON output for the router; and whisper.cpp or
faster-whisper for speech-to-text paired with Piper for text-to-speech.
On the hardware side: a Raspberry Pi 5 and ESP32, a 3D-printed chassis,
2D LIDAR and a camera. And for demonstration, a FastAPI plus HTML/JS live
web interface.

### Slide 14 — Results: Command-Router Metrics, Table 4.1 (6:45–7:10)

Starting with results. This is the published baseline router — text
versus voice input. Response accuracy averaged 91.5%, response time
0.575 seconds, user satisfaction 4.7 out of 5, error rate 4.5%. Almost all
of those errors were multi-step compound instructions, which the router
handles safely by asking a clarifying question rather than guessing.

### Slide 15 — Results: VLM Scene Understanding, Table 4.2 (7:10–7:35)

For the new VLM scene-understanding capability: on a 28-item curated
visual-question-answering set across 7 representative indoor scenes, mean
response latency was 2.95 seconds on a GPU-offloaded dev workstation,
answer accuracy 92.9%, relevance 4.61 out of 5, and — importantly — zero
hallucinations on absent-object probes, with a zero percent timeout rate.
I want to flag this is a preliminary, real measurement, not yet a
validated case-study or user study.

### Slide 16 — Results: VLM Latency Across Hardware, Tables 4.3 & 4.4 (7:35–8:10)

Same 28-item test set, run on three different hardware targets: a GPU, a
CPU-only dev machine, and the actual Pi 5 the wheelchair uses. The key
finding — accuracy stays identical at 92.9% everywhere; only speed
changes. Mean latency goes from 2.95 seconds on GPU to 7.32 seconds on the
Pi 5. The real cost is in cold-start queries — a new scene takes 21
seconds on the Pi 5 versus under 4 on GPU — while warm, follow-up queries
stay close across all three, around 2.6 to 2.9 seconds. That cold-start
gap is exactly what motivates the Hailo-8L accelerator I propose as future
work.

### Slide 17 — Results: Speech I/O, Table 4.5 (8:10–8:40)

For the speech pipeline — Piper TTS into faster-whisper STT, round trip,
on the same 30-utterance set used for router evaluation: mean TTS
synthesis latency 0.097 seconds, mean STT latency 0.888 seconds, word
error rate 11.4%, with 24 of 30 perfect round-trip transcriptions. One
safety-relevant finding I want to highlight: the single word "stop" was
repeatably synthesized and transcribed back as "Top." That's a real
finding, and it's exactly why I propose a redundant, always-on stop
keyword-spotter as future work — the main router shouldn't be the only
thing standing between a spoken "stop" and the chair actually stopping.

### Slide 18 — Results: End-to-End Pipeline, Table 4.6 (8:40–8:55)

Running the full pipeline together — speech in, routing, navigation or
VLM, speech out — cascading error on intent-plus-destination was 0%,
post-STT VLM answer accuracy 87.5%, mean total end-to-end latency 5.688
seconds, and response completeness, meaning every query got both a text
and audio reply, was 100%.

### Slide 19 — Results: Command-Router Design Comparison, Table 4.7 (8:55–9:10)

Comparing router designs directly: the baseline used a general Ollama
model with free-form, post-hoc parsed output; this thesis uses Qwen2.5
with grammar-constrained JSON, validated before dispatch rather than
after. Measured accuracy is comparable — 91.5% baseline versus 91.7%
preliminary here — but the constrained design removes an entire class of
malformed-output failures by construction.

### Slide 20 — Cost, Sustainability & Ethics (9:10–9:35)

A full-specification bill of materials totals 112,500 BDT — LIDAR and the
touchscreen tablet are the largest line items; the as-built prototype I
actually tested comes in around 45,500 BDT by omitting those. On
sustainability: everything runs on-device, so there's no per-query cloud
compute or network energy cost, and the modular, repairable 3D-printed
chassis reduces e-waste versus whole-unit disposal. This maps directly to
four UN Sustainable Development Goals — Good Health and Well-Being through
independent mobility, Industry and Infrastructure through on-device AI
robotics, Reduced Inequalities through accessibility, and Responsible
Consumption through repairable hardware. On ethics: full literature
attribution throughout, and plagiarism and AI-content checks completed
per RUET requirements.

### Slide 21 — Limitations & Future Work (9:35–9:55)

Honestly, four limitations: a single-plane 2D LIDAR that misses obstacles
outside that plane; the VLM evaluation is still preliminary, on a small
image set; VLM latency on the Pi 5 alone is one to four seconds; and true
multi-destination compound commands aren't handled yet. Future work
follows directly: a Hailo-8L accelerator to offload VLM perception,
support for compound voice commands, an optional cloud LLM fallback for
richer chat, and — as I just mentioned — a redundant always-on stop
keyword-spotter.

### Slide 22 — Conclusion (9:55–10:15)

To conclude: I delivered a validated navigation and command-routing core —
a published, peer-reviewed baseline — and extended it with an on-device
VLM, grammar-constrained routing, and a strict safety/AI separation. All
five objectives were met, with evaluation now covering navigation, the
router, the VLM, and the full end-to-end pipeline. The core finding is
that on-device VLM scene understanding can be added to a
safety-validated wheelchair platform without compromising its navigation
safety guarantees. Thank you — I'm happy to take questions.

### Slide 23 — References (skip or ~5s)

*(Typically not narrated aloud — mention only if time allows: "Selected
key references are listed here; the full 61-source bibliography is in the
thesis document.")*

### Slide 24 — Thank You

*(Held on screen during Q&A.)*

---

## Timing summary

| Segment | Slides | Time |
|---|---|---|
| Title + outline | 1–2 | 0:30 |
| Introduction | 3 | 0:55 |
| Literature review + related work | 4–7 | 1:50 |
| Objectives | 8 | 0:40 |
| Methodology | 9–11 | 1:55 |
| Algorithms + tools/hardware | 12–13 | 1:00 |
| Results | 14–19 | 2:25 |
| Cost/sustainability/ethics | 20 | 0:25 |
| Limitations/future work | 21 | 0:20 |
| Conclusion | 22 | 0:20 |
| **Total (through conclusion)** | | **~10:00** |

References (23) and Thank You (24) are held for Q&A and not counted in the
10-minute spoken budget.

## Delivery notes

- The two hardest numbers to get right live-fire are the cold/warm VLM
  latency split (slide 16) and the "stop"→"Top" STT finding (slide 17) —
  both are the kind of thing examiners ask follow-ups about, so know the
  underlying cause of each cold, not just the number.
- If running long, the safest cuts are: slide 5–6 (compress to one
  sentence each), slide 12, and slide 19 — none of them carry a number an
  examiner is likely to probe as hard as slides 16, 17, or 20.
