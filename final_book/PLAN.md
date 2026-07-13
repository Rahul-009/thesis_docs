# Thesis Title

An AI-Enhanced Autonomous Wheelchair with Vision-Language-Based Scene Understanding and Semantic Indoor Navigation Using ROS2

# Autonomous Wheelchair VLM + ROS2 Architecture Plan

Project: Autonomous wheelchair, indoor use (v1), ROS2-based, Raspberry Pi 5 + USB camera.
VLM: Moondream (edge-optimized vision-language model).

---

## 1. Design Principle: Separate Safety-Critical Control from AI Interaction

The most important architectural rule for this project:

- **Safety-critical layer** (obstacle avoidance, stopping, driving) must run at deterministic,
  low-latency rates (10-30Hz) using LIDAR/ToF/ultrasonic + Nav2. It must NEVER depend on VLM or
  LLM inference latency (multi-second calls).
- **AI interaction layer** (VLM scene queries, voice assistant, personal-assistant chat) is
  best-effort, event/voice-triggered, and has zero authority to directly command `/cmd_vel`.
- Hardware e-stop sits outside ROS2 entirely / highest priority must work even if all AI nodes
  crash or hang.
- VLM and command-router nodes run as separate processes from Nav2, ideally with resource limits
  (cgroup memory caps), so a crash/OOM in the AI stack can't take down navigation.

---

## 2. Hardware / Platform Constraints

- Raspberry Pi 5 (8GB recommended), active cooling required for sustained inference workloads.
- CPU-only inference (Pi5 has no ML-capable GPU): expect ~1-4s per Moondream query, not real-time
  per-frame captioning. Design around event-driven queries, not continuous frame analysis.
- Optional accelerator: Hailo-8L AI HAT+ (26 TOPS, official Pi5 M.2 accessory) useful for
  higher-frequency object detection/segmentation; Moondream itself likely stays on CPU unless a
  compiled Hailo build is available.
- USB camera via `v4l2_camera` / `usb_cam` ROS2 driver.
- Separate sensors for navigation safety: LIDAR / ToF / ultrasonic (independent of the camera/VLM
  pipeline).

---

## 3. Model Stack

| Component                 | Model                                  | Notes                                                                                                                                                                                                       |
| ------------------------- | -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Vision (VQA)              | Moondream2, quantized INT8/INT4 (GGUF) | ~1.5-2GB RAM, edge-optimized                                                                                                                                                                                |
| Command router + chat LLM | Qwen2.5-1.5B-Instruct (Q4 GGUF, ~1GB)  | Unified model: grammar-constrained JSON for command routing, freeform generation for assistant chat mode (see §7.3). Upgrade to two-tier (0.5B router + separate 3B chat model) if chat quality disappoints |
| STT                       | whisper.cpp (tiny/base, quantized)     | ~150-300MB, low latency for short commands                                                                                                                                                                  |
| Wake word                 | openWakeWord (or similar)              | Always-on, cheap, avoids continuous STT running                                                                                                                                                             |
| TTS                       | Piper                                  | Fast, lightweight, good quality on CPU                                                                                                                                                                      |

RAM budget check (8GB Pi5): Moondream (~2GB) + Qwen0.5B (~0.5GB) + Whisper (~0.3GB) + ROS2/Nav2 +
OS overhead should fit comfortably; monitor peak usage during integration testing.

---

## 4. ROS2 Node Graph (overall)

```
[USB Cam] --v4l2_camera--> /image_raw --[image_throttle]--> /image_throttled
                                                                   │
[Mic] --wake word--> [whisper.cpp STT] --> /voice_transcript (String)
                                                   │
                                          [command_router_node]
                              (Qwen2.5-1.5B-Instruct, grammar-constrained JSON;
                               same model switches to freeform mode for "chat" intent)
                                                   │
        ┌───────────────┬──────────────────┬────────────────────┬───────────┬────────────┐
     navigate           stop            vlm_query          teach_location  unknown       chat
        │                │                   │                    │           │            │
[Nav2 action client] [cancel Nav2 task]  [vlm_node]      [save AMCL pose   [TTS ask   [chat session:
 NavigateToPose                          (Moondream)      to semantic_map]  clarifying  rolling history,
        │                                    │                              question]   freeform reply]
        ▼                                    ▼                                                │
Nav2 (planner/controller/costmap,       /vlm_response, /vlm_scene_description                  │
built from LIDAR  real-time obstacle           │                                              │
avoidance, independent of voice pipeline)       ▼                                              ▼
        │                                 [Piper TTS priority queue] <───────────────── (nav status
        ▼                                        │                                       preempts chat)
goal feedback/status ─────────────────────────────┴──> speaker

-------- completely separate, safety-critical path --------
[LIDAR/ToF] --> [Nav2: costmap, planner, controller] --> /cmd_vel --> motor driver
[Bump sensors / hardware e-stop] --> highest priority, bypasses all software layers
```

---

## 5. Voice → Navigation (indoor, semantic map)

### 5.1 Prerequisite: Semantic map (one-time setup)

1. Build occupancy map of the house using `slam_toolbox`.
2. Store named waypoints in `semantic_map.yaml`:
   ```yaml
   locations:
     bedroom: { x: 4.2, y: 1.8, yaw: 1.57, frame: "map" }
     kitchen: { x: -1.0, y: 3.4, yaw: 0.0, frame: "map" }
     living_room: { x: 0.5, y: -2.1, yaw: 3.14, frame: "map" }
   ```
3. New locations can be taught by voice ("save this spot as bedroom") router captures current
   AMCL pose estimate and appends to the YAML.

### 5.2 Command routing with a tiny local instruct LLM

- Serve Qwen2.5-1.5B-Instruct via `llama-server` (llama.cpp, OpenAI-compatible HTTP API) on
  localhost separate process from ROS2 nodes, swappable without code changes, no network
  dependency (loopback only). Same served model is reused for assistant chat mode (§7.3).
- **Grammar-constrained JSON output** (GBNF) the model must always return a well-formed object,
  never free text:
  ```gbnf
  root ::= "{" ws "\"intent\":" ws intent "," ws "\"destination\":" ws dest "," ws "\"query\":" ws query ws "}"
  intent ::= "\"navigate\"" | "\"stop\"" | "\"vlm_query\"" | "\"teach_location\"" | "\"chat\"" | "\"unknown\""
  dest ::= "null" | string
  query ::= "null" | string
  string ::= "\"" [^"]* "\""
  ws ::= [ \t\n]*
  ```
- System prompt is rebuilt on every request from the current `semantic_map.yaml`, so the model
  only ever knows about rooms that actually exist (reduces hallucination, grounds output).
- **Validation layer (non-negotiable):** never trust LLM output blindly for anything that moves
  the chair. Before dispatching a Nav2 goal, verify `destination` exists in `semantic_map.yaml`;
  if not, ask for clarification via TTS instead of guessing.
- Latency: ~sub-second for a 1.5B Q4 model generating ~20-30 tokens router LLM is not the
  bottleneck; STT dominates end-to-end latency for nav commands.
- Note: `command_router_node` and `vlm_node` are unlikely to run inference concurrently in
  practice (a voice turn is either a nav command or a vision query), so CPU contention between
  the two models is a minor concern relative to peak RAM budget.
- **Every utterance is classified before anything else** even during an active chat session,
  each new transcript is run through intent classification first. Only `intent="chat"` (or
  `"unknown"`) falls through to chat continuation; `navigate`/`stop` always preempt an ongoing
  chat session (see §7.3c).

### 5.3 "Stop" command latency consideration

Routing `stop` through STT → LLM → JSON adds a few hundred ms. Optional hardening: a redundant,
always-on keyword spotter trained on "stop" (e.g. custom openWakeWord model) that bypasses the
LLM entirely and calls `cancelTask()` directly. Does not replace the hardware e-stop, but tightens
the voice-driven stop path.

---

## 6. VLM Node Design Notes

- Load Moondream once at startup (ROS2 lifecycle node `on_configure`), not per-request.
- Run inference in a separate thread/process from the ROS2 executor never block on inference,
  so the node stays responsive to other topics (e-stop, diagnostics) during a query.
- Frame buffer: keep only the latest frame (1-slot buffer), always answer using the most recent
  image; don't queue stale frames.
- Prompting: use VQA mode for interactive queries ("what's in front of me?"), optional slow
  ambient captioning mode (every 10-15s, low priority, non-blocking) if continuous narration is
  wanted later.
- Timeout handling: cancel/report gracefully if inference exceeds ~8s rather than stacking
  requests.
- Integration point: on Nav2 goal `ABORTED` (e.g. persistently blocked path), trigger a one-off
  VLM query on the current frame ("what's blocking the path?") and relay the answer via TTS
  gives the user an explanation instead of silence.

---

## 7. Personal Assistant Mode + UI

Goal: beyond navigation/vision utility, let the user spend time interacting with the assistant
(conversation, companionship, entertainment, reminders).

### 7.1 Recommendation: add a companion touchscreen (not voice-only)

- Small display (5-7"), armrest-mounted, touch input.
- **Primary reasoning: accessibility, not novelty.** Many wheelchair users have speech or hearing
  impairments a voice-only assistant excludes exactly the population this device serves. A
  screen also gives a much richer output surface than TTS alone (VLM scene descriptions as
  text/images, conversation history, confirmations, reminders/calendar, video calls).
- **Main tradeoff:** added complexity/cost (another display + touch input path, more UI code,
  more power draw on a battery-constrained platform) vs. real accessibility/usability gain (visual
  fallback in noisy rooms, silent input option, richer output modality than audio).

### 7.2 Suggested integration approach (to detail later)

- Local web app (served from the Pi5) subscribing/publishing to the same ROS2 topics used by
  voice (`/voice_transcript`, `/vlm_response`, Nav2 goal status), via a rosbridge/websocket layer
  avoids duplicating logic between voice and touch input paths.
- Touch input can feed the same `command_router_node` pipeline (bypassing STT, going straight to
  intent JSON or a simpler button-driven intent) so navigation/VLM/assistant logic stays unified
  regardless of input modality.

_(UI framework choice, rosbridge setup, and screen/tab layout still to be detailed in a follow-up
pass. §7.3 below covers how "assistant chat" mode differs from task-oriented voice commands.)_

### 7.3 Voice Assistant / Chat Mode Model, Triggering, Concurrency

**a) Which model.** The tiny router LLM alone is too weak for actual companionship conversation
(thin, repetitive, weak general knowledge). Two options:

- **Option A single unified model (recommended for v1):** Qwen2.5-1.5B-Instruct (already in the
  model stack, §3) handles both jobs grammar-constrained JSON for command routing, freeform
  generation for chat. One model/process, simplest RAM story alongside Moondream (~2GB) and
  Whisper (~0.3GB) on an 8GB Pi5. Chat quality is modest ("pleasant small-talk companion," not
  GPT-level) but workable.
- **Option B two-tier:** keep a tiny 0.5B model for fast always-on command classification, and
  load a separate larger model (Qwen2.5-3B-Instruct or Phi-3.5-mini, ~2GB Q4) only when the router
  detects `intent="chat"`. Better conversation quality, more RAM/complexity; acceptable extra load
  latency since chat isn't on the safety-critical path.
- **Optional enhancement:** cloud LLM fallback for chat mode specifically when home Wi-Fi is
  available, since chat (unlike nav/VLM) isn't safety-critical. Local model remains the guaranteed
  offline baseline.

**b) How it's triggered.** Same wake word gates all voice input no separate wake word for chat.

- The router's intent classification routes an utterance to `chat` vs. a command (see the `chat`
  intent added to the GBNF grammar in §5.2).
- On `intent="chat"`, `command_router_node` enters a **session state**: subsequent transcripts are
  appended to a rolling conversation history and sent to the model in freeform mode; replies go to
  TTS.
- Session ends on a silence timeout (~20-30s), an explicit "stop chatting," or a touch on the UI
  falls back to wake-word-gated single-command mode. A session feels far more natural than
  re-waking for every conversational turn.
- Clear "listening" indicator (screen icon/LED + short tone) during an active session.
- The touchscreen (§7.1) can also offer an explicit **"Talk" button** as an alternative trigger
  useful for reliability and for users who'd rather not depend on wake-word detection.

**c) Can it be used while navigating yes, with two safeguards:**

- **Commands always preempt chat.** Every incoming transcript even mid chat-session is run
  through intent classification first (§5.2); only `chat`/`unknown` falls through to conversation
  continuation. If the user says "stop" mid-conversation, it's caught as a command, not chat
  content.
- **CPU scheduling don't let chat generation starve Nav2.** On a 4-core Pi5, a 1-3s chat
  generation could in principle delay STT/router processing of a new "stop." Mitigations: give the
  Nav2 process higher OS priority (lower `nice` value) or a cgroup CPU reservation so its control
  loop is never starved; cap whisper.cpp/llama.cpp thread counts (e.g. 2 each) rather than letting
  either grab all cores; cancel in-flight chat generation if a wake word fires mid-reply.
- **TTS output arbitration.** Nav status announcements ("arriving at the bedroom," "path blocked")
  and chat replies share one speaker the TTS node needs a priority queue so navigation-relevant
  announcements can interrupt an ongoing chat reply (reflected in the node graph, §4).

Net effect: navigation and chat remain fully independent processes (consistent with §1's
safety/AI-layer separation), with command-check-first ordering and OS scheduling priority as the
two mechanisms keeping "stop" reliable even mid-conversation.

---

## 8. Future Improvements

Ideas beyond the v1 scope above not required for a working system, worth revisiting once the
core loop (nav + VLM queries + basic chat) is proven out.

- **Cloud LLM fallback for chat mode** richer conversation quality when home Wi-Fi is available,
  local model remains the offline baseline (see §7.3a).
- **Multi-turn/compound voice commands** e.g. "go to the kitchen, then the bedroom"; would need
  either a larger local model or explicit sequencing logic in `command_router_node`.
- **Hailo-8L acceleration** offload object detection/segmentation to free CPU for LLM/VLM work;
  investigate whether a compiled Hailo build of Moondream becomes available.
- **Ambient/ongoing scene narration** low-priority periodic captioning (every 10-15s) for users
  who want continuous description rather than only query-driven responses.
- **Reminders / calendar / routine integration** medication reminders, appointments, etc.,
  surfaced through the same chat/UI channel.
- **Video calling from the UI tab** extends the touchscreen beyond assistant chat into a general
  communication device.
- **Multi-room/multi-floor semantic maps** extending indoor-only (v1) scope to handle transitions
  between floors or larger multi-room layouts, elevator interaction, etc.
- **Outdoor navigation** explicitly out of scope for v1 (indoor only); would need GPS, different
  obstacle assumptions, weatherproofing, and a much larger perception stack.
- **Personalization/voice profile** recognize the primary user's voice specifically, reduce false
  triggers from other people/TV in the room.
- **Long-term memory for the assistant** persist facts across sessions (e.g. user preferences,
  past conversations) rather than only a rolling in-session history.
- **Redundant "stop" keyword spotter** always-on lightweight spotter bypassing the LLM entirely
  for the stop command (mentioned as optional hardening in §5.3); revisit if real-world testing
  shows the LLM path isn't fast/reliable enough.

---

## 9. Open Items / Next Steps

- [ ] Benchmark raw Moondream inference latency on target Pi5 hardware (validates latency
      assumptions above).
- [ ] Scaffold `wheelchair_vlm` ROS2 package (lifecycle node, threaded inference, throttled image
      subscriber).
- [ ] Scaffold `command_router_node` (llama.cpp HTTP call, GBNF grammar file, prompt template,
      semantic-map validation, Nav2 `BasicNavigator` goal dispatch).
- [ ] Define `semantic_map.yaml` initial contents from a real SLAM map of the target house.
- [ ] Decide on tiny-LLM upgrade path (0.5B → 1.5B) based on real misclassification rate.
- [ ] Design personal-assistant UI (tab layout, rosbridge integration, chat vs. task-command mode
      distinction).
- [ ] Decide on always-on "stop" keyword spotter vs. relying on router LLM path only.
