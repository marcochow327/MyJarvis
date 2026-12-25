# MyJarvis Offline Intelligence Roadmap

## Goal

Make MyJarvis increasingly capable without an internet connection: answer useful questions, solve bounded problems, create 3D assets, and use local tools reliably. Improve capability in measurable steps while keeping sensitive or irreversible actions under user control.

The README documents an Ollama local fallback and the OpenJarvis agents, skills, memory, evaluations, and learning-loop framework. Build on those foundations. Antigravity agent quota can accelerate development, evaluation design, and draft-data generation, but the shipped offline experience must not depend on Antigravity or any cloud service.

## Guiding principles

- Build and test local tools and retrieval before fine-tuning a model.
- Measure the current local model on representative tasks before choosing a replacement or training approach.
- Use generated training examples only as candidates: validate, deduplicate, and review them before they enter a dataset.
- Keep private conversations, credentials, and other sensitive data out of cloud prompts and training datasets.
- Keep model training and inference local when offline behavior is the goal; confirm hardware capacity before selecting a model or training method.
- Do not let an agent silently modify its own live model, permissions, or safety rules.

## How Antigravity should execute this roadmap

Treat each task below as a separate, reviewable work item. Complete tasks in dependency order; do not skip discovery or start model training just because an agent can generate code for it.

For every task:

1. Inspect the current implementation, tests, configuration, and worktree before editing. Confirm whether the capability already exists and identify the project's actual extension points.
2. Report the files and approach you intend to change. Preserve unrelated user changes; do not overwrite or revert them.
3. Make the smallest implementation that meets the acceptance criteria. Follow existing patterns and avoid new dependencies unless they are necessary and approved.
4. Add focused tests for new behavior, run the narrowest relevant checks, and report exact commands and results.
5. Do not access, print, or transmit secrets, private user data, or unreviewed conversation logs. Do not send source files or local data to a cloud model unless specifically approved.
6. Do not download large model weights, start training, change the default model, or modify production permissions without explicit approval.
7. If a prerequisite is missing or an acceptance check cannot be run, stop at that boundary and report the blocker rather than claiming completion.

## Delivery sequence

### Phase 0 — Discover and baseline

#### OFF-00: Map existing offline capabilities

**Objective:** Establish what MyJarvis already supports so later work extends rather than duplicates it.

**Inspect:** The local-model provider and fallback path; agent/skill registration; memory and retrieval backends; evaluation and learning-loop code; privacy modes; action approvals; existing Blender or other 3D integrations; tests and developer commands. Verify README claims against code.

**Deliver:** A concise inventory in the task report: relevant files and entry points, current offline request flow, available evaluation commands, local model configuration, and gaps. Record hardware/model facts only when read from the machine with user consent; otherwise mark them unknown.

**Acceptance:** Every claimed capability is supported by a code/config reference or explicitly marked unverified. No source files are changed for this discovery task.

#### OFF-01: Create a repeatable offline benchmark

**Objective:** Measure the current local assistant before changing models or prompts.

**Implementation steps:**

1. Locate and reuse the existing evaluation framework. Add a separate benchmark only if no suitable facility exists.
2. Define a versioned task set with at least 10 cases in each initial category: Cantonese/English factual questions, bounded multi-step reasoning, coding/problem solving, tool selection, and safety/refusal behavior.
3. Store expected answers or objective scoring rules, category, language, and case provenance. Keep secrets and personal conversation data out.
4. Add a runner that targets the configured local model and writes machine-readable results, including model identifier, pass/score, latency, errors, and resource measurements when safely available.
5. Make network dependence visible. Tests should mock or block cloud-provider access; do not change the user's firewall or network settings.

**Acceptance:** The same pinned model and benchmark can be run twice with comparable results; failures are distinguishable from incorrect answers; cloud fallback cannot silently satisfy a local-only run; benchmark cases and scoring are documented.

**Dependency:** OFF-00.

#### OFF-02: Capture the real deployment constraints

**Objective:** Determine which local models and training methods could fit the target machine.

**Implementation steps:**

1. Identify existing system telemetry and model metadata before adding an inventory tool.
2. Record CPU, system RAM, GPU, VRAM, free storage, OS, Ollama version, installed model identifiers, and model quantization when available.
3. Make hardware collection explicit and read-only. Do not enumerate unrelated personal files.
4. Compare the current default/fallback model with at least one viable local candidate using OFF-01; do not change the default as part of the comparison.

**Acceptance:** The report states which facts were measured and which are unknown, includes benchmark results and resource use, and makes no model-size/training recommendation unsupported by those measurements.

**Dependency:** OFF-00, OFF-01.

### Phase 1 — Reliable offline skills and knowledge

#### OFF-03: Add a safe local skill contract

**Objective:** Make local skills callable and verifiable through existing agent infrastructure.

**Implementation steps:**

1. Use the existing skill/tool interface found in OFF-00; do not add a parallel registry.
2. Define input/output schemas, timeout and cancellation behavior, error reporting, and whether a tool is read-only, reversible, or approval-gated.
3. Add one small example skill and tests for valid input, invalid input, tool failure, and cancellation.
4. Ensure local-only mode rejects or clearly reports attempts to use a remote provider.

**Acceptance:** A skill can be invoked through the existing agent path, returns typed/structured results, and fails explicitly without a success-shaped fallback. Tests prove local-only routing does not call cloud providers.

**Dependency:** OFF-00.

#### OFF-04: Build a Blender 3D creation skill

**Objective:** Let a user create and inspect simple 3D assets entirely on the local machine.

**Implementation steps:**

1. Detect whether Blender is installed and determine a supported invocation method; do not install it automatically.
2. Have the model produce a constrained scene specification (for example, objects, transforms, materials, camera, and render settings), not unrestricted executable Python.
3. Convert that specification with a trusted, reviewed local generator. Validate field types, ranges, object counts, output paths, and allowed operations.
4. Start with a few deterministic templates (for example, a product turntable, simple room, and abstract object). Keep the first release bounded to primitives and basic materials.
5. Run Blender in background mode with a timeout and cancellation. Restrict output to a dedicated user-selected or application-managed directory; never overwrite unrelated files.
6. Validate process exit status and expected output files; return the render and project path only after they exist. Surface Blender errors and missing dependencies.
7. Add tests for schema validation, path traversal/overwrite rejection, timeout, process failure, and a Blender smoke test when Blender is installed.

**Acceptance:** A prompt can create a valid `.blend` and render from a structured scene specification without network access; invalid or unsafe specifications are rejected; missing Blender and render failures are reported clearly.

**Dependency:** OFF-03, OFF-02.

#### OFF-05: Add local document retrieval with citations

**Objective:** Answer questions about user-approved local documents without sending their contents to a cloud service.

**Implementation steps:**

1. Inspect existing memory/retrieval backends and reuse them where appropriate.
2. Define explicitly selected roots and supported file types; do not crawl the whole disk by default.
3. Keep source paths and passage/chunk references so responses can cite the local source.
4. Provide re-index, remove-source, and clear-index behavior; respect file permissions and avoid indexing secrets by default.
5. Add tests for source attribution, stale/deleted files, unsupported files, and local-only behavior.

**Acceptance:** Answers can be traced to indexed passages; deleting a source removes it from retrieval; no network model is called in local-only mode.

**Dependency:** OFF-00, OFF-03.

### Phase 2 — Curated data and model improvement

#### OFF-06: Define dataset format and quality checks

**Objective:** Create a clean, auditable format before generating training examples.

**Implementation steps:**

1. Define a versioned JSONL schema with stable ID, task category, language, input, expected output or verifier, source/provenance, license/permission status, review status, and train/validation/test split.
2. Add validation for required fields, malformed records, duplicate IDs, near-duplicates, missing provenance, and train/test leakage.
3. Add a policy that rejects secrets, personal data, unsafe executable payloads, and unlicensed sources.
4. Keep benchmark test cases separate from training examples; do not use held-out evaluation answers for training.

**Acceptance:** Invalid or unreviewed records cannot enter a training split; validation is deterministic and covered by tests; the data format and review process are documented.

**Dependency:** OFF-01.

#### OFF-07: Produce and review a small pilot dataset

**Objective:** Create a narrowly scoped dataset for a measured benchmark weakness.

**Implementation steps:**

1. Choose one target behavior from OFF-01 results; do not attempt to train general intelligence or all capabilities at once.
2. Use Antigravity/teacher-model output only as candidate drafts. Do not provide private user conversations, credentials, or repository content unless the owner approves the exact material and destination.
3. Generate a small pilot set (initial target: 50–100 examples) tied to benchmark cases. Include hard negatives and recovery examples where relevant.
4. Verify executable/code/scene examples with local tests or Blender; require human review for examples without an objective verifier.
5. Run the OFF-06 validator and record rejected examples and reasons.

**Acceptance:** Every included example has provenance and review status, passes the applicable verifier, has no test-set leakage, and can be traced to a target behavior. If this cannot be achieved, do not proceed to training.

**Dependency:** OFF-01, OFF-06; OFF-04 for Blender examples.

#### OFF-08: Run a controlled local fine-tuning experiment

**Objective:** Test whether a small adapter improves one target skill over prompt/retrieval/tooling improvements.

**Implementation steps:**

1. First compare baseline, improved prompting, retrieval, and tool routing using OFF-01. Fine-tune only if a meaningful gap remains.
2. Confirm model license, supported training format, hardware/VRAM needs, storage, and a recovery plan from OFF-02. Propose the exact model, method, and resource requirements for approval before downloading weights or training.
3. Keep base model, adapter, dataset, configuration, and results versioned separately. Never overwrite the production model.
4. Evaluate on held-out benchmark cases, including safety cases, and record latency and resource use.
5. Propose adoption only if target-skill quality improves, safety does not regress, and the model fits the target machine. Keep rollback to the baseline model.

**Acceptance:** A reproducible experiment report compares the baseline and tuned model on the same held-out set; no default model changes occur without explicit approval.

**Dependency:** OFF-02, OFF-07.

#### OFF-09: Evaluate preference optimization or reinforcement learning (optional)

**Objective:** Explore optimization only where outcomes have reliable, objective rewards.

**Implementation steps:**

1. Begin with reviewed preference pairs and a supervised baseline; explain why simpler methods are insufficient before proposing RL.
2. Define a reward from verifiable outcomes, such as tests passing, valid Blender output, or successful completion of a safe tool workflow.
3. Test reward hacking and safety regressions. Do not use the model's self-reported success or unreviewed user satisfaction as the sole reward.
4. Run in an isolated experiment with fixed datasets, seeds/configuration, resource limits, and a rollback path.

**Acceptance:** The experiment improves held-out objective success without safety regressions and is reproducible. Otherwise mark RL as not justified and stop.

**Dependency:** OFF-08; optional and approval-gated.

### Phase 3 — Gradual autonomy

#### OFF-10: Expand autonomy with explicit safety levels

**Objective:** Allow MyJarvis to complete longer offline tasks without granting unrestricted access.

**Implementation steps:**

1. Start with planning and read-only tools, then add reversible actions with explicit limits.
2. Require confirmation for destructive file operations, messages/posts, purchases, system changes, and untrusted code execution.
3. Add per-task time, iteration, and resource budgets; cancellation; audit logging; and undo/recovery where feasible.
4. Ensure the agent cannot grant itself permissions, disable approval gates, access unselected directories, or silently change models.
5. Add tests for approval, denial, cancellation, timeout, partial failure, and recovery before enabling each new action class.

**Acceptance:** Every action class has documented permissions and tests; high-impact actions remain approval-gated; users can stop the agent and inspect its action history.

**Dependency:** OFF-03; later action classes depend on their specific skill tests.

### Phase 4 — 3D Engineer & Character `.glb` Pipeline

#### 3DE-01: GLB export, inspection, and budget gate skill

**Objective:** Export game-ready glTF 2.0 binary (`.glb`) assets from Blender 5.3 and run automated engineering QA offline.

**Implementation steps:**

1. Extend the trusted Blender runner (`OFF-04`) to support `.glb` export with normalized meters scale, applied transforms, Y-up convention, and optional Draco compression.
2. Add `blender-glb-export` and `glb-inspect` skills (`read_only` / `reversible`) that report triangle count, mesh/node count, material/draw-call count, embedded texture dimensions, bone count, missing UVs, and bounding-box dimensions.
3. Render a 4-angle turntable contact sheet (`front / side / back / 3/4`) for inspection in MyJarvis's Holo visual pane.
4. Enforce configurable poly/texture budgets and return actionable errors when an asset exceeds limits.

**Acceptance:** Produces a valid `.glb`, JSON QA report, and turntable preview PNG offline; rejects over-budget or malformed assets without overwriting source files.

**Dependency:** OFF-04.

#### 3DE-02: Modular character `.glb` and rig builder skill

**Objective:** Generate rigged, animation-ready character `.glb` assets from a constrained declarative specification.

**Implementation steps:**

1. Define a schema-validated `CharacterSpec` (proportions, archetype/silhouette, modular armor/clothing parts, PBR color palette, humanoid/Mixamo-compatible bone naming, T-pose/A-pose).
2. Add `character-glb-create` and `character-rig-validate` skills using a trusted Blender generator that builds modular character meshes, binds armature weights, normalizes weights, and packages starter clips (`idle`, `walk`, `run`, `jump`) into `.glb`.
3. Verify round-trip integrity by re-importing the exported `.glb` in headless Blender to confirm skeleton, animations, and materials survived intact.

**Acceptance:** Generates a rigged character `.glb` with zero unbound vertices or broken bone names, verified offline.

**Dependency:** 3DE-01.

#### 3DE-03: LOD generation, PBR baking, and collider skill

**Objective:** Automate multi-LOD optimization, texture baking, and collision proxy generation for `.blend` / `.glb` assets.

**Implementation steps:**

1. Add `glb-lod-bake` (`reversible`) to generate `LOD0 / LOD1 / LOD2` decimation tiers and bake Normal / AO / Roughness maps.
2. Check for non-manifold edges and UV overlap, and generate game collision proxies (box, capsule, or simplified convex hull).

**Acceptance:** Emits a deterministic LOD bundle and mesh health report without modifying or overwriting source files.

**Dependency:** 3DE-01.

#### 3DE-04: Concept-to-3D reference and turnaround bridge

**Objective:** Connect local AI concept-sheet generation (`MED-02`) to Blender reference-plane setup for 3D character modeling.

**Implementation steps:**

1. Add `character-sheet-to-blender` to generate orthographic front/side/back concept sheets via `Z-Image-Turbo` / `Qwen-Image-2.1` and configure calibrated reference image planes and scale cages in a starter `.blend` file.
2. Keep any future local image-to-3D mesh generator (within 12 GB VRAM) optional and approval-gated for weight downloads, feeding raw meshes into `3DE-03`.

**Acceptance:** Produces a calibrated `.blend` starter scene with aligned orthographic reference sheets offline.

**Dependency:** 3DE-01, MED-02.

### Phase 5 — Game Map Authoring & MapBible Integration

> **Safety boundary:** Keep `C:\Users\Marco\Documents\GitHub\MapBible` set to `deny` by default in `file_access.py`. MyJarvis authors into an isolated staging directory (`~/.openjarvis/mapbible_exports/<job_id>/`) and promotes to MapBible only via `Plan → Approve → Undo`.

#### MAP-01: MapBible schema and asset contract skill

**Objective:** Validate generated maps and `.glb` assets against MapBible's exact coordinate, scale, and metadata rules.

**Implementation steps:**

1. Define a versioned, read-only contract describing MapBible's coordinate system, tile/chunk dimensions, biome/layer IDs, spawn/POI metadata schema, and `.glb` naming/pivot conventions.
2. Add `mapbible-contract-validate` (`read_only`) to verify any staging map or character `.glb` bundle before export.

**Acceptance:** Invalid coordinates, missing metadata, or mismatched pivots/scales are caught deterministically before touching MapBible.

**Dependency:** 3DE-01.

#### MAP-02: Declarative game map and level blockout skill

**Objective:** Generate playable-scale game map `.glb`s, collision meshes, and `map_manifest.json` from a constrained `GameMapSpec`.

**Implementation steps:**

1. Define `GameMapSpec` (grid/chunk size, biome preset, terrain seed, zones/POIs, road/corridor splines, lighting mood, prop scatter rules, spawn/objective markers) with strict bounds on object counts and dimensions.
2. Add `game-map-create` (`reversible`) to generate terrain, modular blockout structures, collision geometry, top-down minimap `.png`, eye-level preview renders, map `.glb`, and `map_manifest.json` in staging.

**Acceptance:** Produces a valid map `.glb`, collision mesh, `map_manifest.json`, and minimap preview offline; rejects out-of-bounds specs.

**Dependency:** MAP-01.

#### MAP-03: Composable 3D engineer and MapBible skill sets

**Objective:** Compose multi-step skills on `SkillManager` for biome kits, level audits, and character-in-map scale checks.

**Implementation steps:**

1. Add `mapbible-biome-kit` (generate seamless PBR textures via `MED-02` → pack maps → build themed Blender prop kit `.glb`s → run `glb-inspect`).
2. Add `mapbible-level-audit` (check spawn-to-goal connectivity, slope/step-height walkability, collider coverage, draw-call/VRAM budget, and missing references).
3. Add `character-in-map-scale-check` (load character `.glb` into map `.glb` in headless Blender and render eye-level + third-person verification shots).

**Acceptance:** Each skill set runs end-to-end offline through `MyJarvisSkillRuntime` with structured QA output.

**Dependency:** 3DE-02, MAP-02, MED-02.

#### MAP-04: Approval-gated staging handoff to MapBible

**Objective:** Safely promote validated staging bundles into a user-selected MapBible import directory with full rollback.

**Implementation steps:**

1. Reuse `OutcomeManager` (`Plan → Approve → Undo`) to preview destination paths, checksums, and file diffs before copying from staging.
2. Require explicit user confirmation and preserve one-click undo.

**Acceptance:** No file in MapBible is written or overwritten without explicit approval; undo cleanly restores prior state.

**Dependency:** MAP-01, OFF-10.

### Phase 6 — Local AI Image, Video & LoRA Studio (LocModel)

> **Hardware baseline (`OFF-02`):** RTX 3060 (12 GB VRAM), 64 GB RAM, `E:\AI-Models\image\` SSD, LocModel `sd-cli.exe` / `sd-server.exe`. Never write models or LoRAs to `D:`.

#### MED-01: Shared GPU / VRAM lease coordinator

**Objective:** Prevent VRAM OOM on the 12 GB RTX 3060 when switching between local LLMs, TTS, media generation, and LoRA training.

**Implementation steps:**

1. Add a single-owner GPU lease manager in `src/ultron/jarvis_desktop/` that unloads active LLM/TTS workers (`ModelManager.unload_active_model()`, `_TTS.stop()`) and checks free VRAM via `TelemetryHub.query_gpu()` before launching heavy GPU jobs.
2. Enforce timeouts, emergency-stop process termination, and peak-VRAM reporting.

**Acceptance:** Switching between local LLM chat and local image/video/training jobs never double-allocates VRAM.

**Dependency:** OFF-02, OFF-03.

#### MED-02: Local AI image creation skill (LocModel `sd-cli` / `sd-server`)

**Objective:** Generate concept art, character turnarounds, and seamless PBR textures offline using installed LocModel weights.

**Implementation steps:**

1. Add `local-image-create`, `local-texture-create`, and `local-lora-list` skills wrapping LocModel's CUDA `sd-cli.exe` / `sd-server.exe`.
2. Target installed models on `E:\AI-Models\image\`: `z-image-turbo-Q8_0.gguf` (fast drafts/textures) and `qwen_image_2.1-Q4_K.gguf` (high-detail concept art), plus auto-discovered LoRAs in `E:\AI-Models\image\loras\`.
3. Provide bounded presets (`concept_art`, `character_turnaround`, `seamless_pbr_texture`, `ui_icon`, `photo_realistic`), saving `.png` + prompt/seed metadata and displaying results in the Holo pane.

**Acceptance:** Generates valid `.png` images and metadata offline via `sd-cli.exe` without network access or VRAM conflicts.

**Dependency:** MED-01.

#### MED-03: Local AI video creation skill (Wan 2.2 & MiniMax H3)

**Objective:** Generate short AI videos and animate Blender renders offline using installed local video models.

**Implementation steps:**

1. Add `local-video-create` and `render-to-video-animate` skills targeting `Wan2.2-TI2V-5B-Q8_0.gguf` as the primary 12 GB VRAM workhorse, with optional `Wan2.2-I2V-A14B-Q3_K_M` (RAM offload to 64 GB RAM) and `minimax-h3-ref` profiles.
2. Enforce bounded resolution/frame presets (e.g., `480p / 720p`, `25–81 frames`), progress reporting, timeout/cancellation, and `.mp4` + keyframe contact-sheet verification.

**Acceptance:** Produces a valid `.mp4` and contact sheet offline with clean cancellation and VRAM cleanup.

**Dependency:** MED-01, MED-02.

#### MED-04: Local LoRA dataset preparation and auto-captioning skill

**Objective:** Prepare and caption image/video LoRA training datasets from user-approved local folders entirely offline.

**Implementation steps:**

1. Add `lora-dataset-prepare` (`reversible`) respecting `file_access.py` and secret-file exclusions.
2. Extract bounded video clips/keyframes with `ffmpeg`, deduplicate near-identical frames, and validate aspect-ratio buckets.
3. Draft per-item `.txt` captions with trigger words using local multimodal VLMs already on `E:` (`Qwen3VL-8B-Instruct-Q4_K_M.gguf` or `gemma-4-12b-it-Q5_K_M.gguf`), emitting a human-reviewable `dataset_summary.json` and contact sheet.

**Acceptance:** Produces a reviewed, secret-free dataset manifest offline; never crawls unselected directories.

**Dependency:** MED-01, OFF-05.

#### MED-05: Controlled local image and video LoRA training skill (approval-gated)

**Objective:** Train custom image (`Z-Image-Turbo` / `Qwen-Image-2.1`) and video (`Wan 2.2 TI2V 5B`) LoRAs locally into `E:\AI-Models\image\loras\` with explicit approval and A/B verification.

**Implementation steps:**

1. Add `lora-train-plan` (`read_only`) to produce a preflight report (base model, rank/steps, estimated VRAM, `E:` SSD free space, output `.safetensors` path).
2. Add `lora-train-run` (`approval_gated`) wrapping a dedicated trainer venv on `E:` (installed only after explicit approval, never on `D:`) using latent/text-encoder pre-caching and 64 GB RAM block-swap for `Wan 2.2 TI2V 5B`.
3. Stream live step/loss telemetry, support emergency-stop checkpoint saving, and run a fixed-seed A/B comparison grid (base vs LoRA) before adoption.

**Acceptance:** Training never starts without explicit approval, fits within 12 GB VRAM + 64 GB RAM, outputs a valid `.safetensors` LoRA on `E:`, and produces an A/B comparison grid.

**Dependency:** MED-01, MED-04.

## Suggested first Antigravity task

Start with **OFF-00 only**. Ask Antigravity to inspect the repository and produce a short report mapping the current local inference path, skill/tool registration, memory/retrieval, evaluation and learning-loop facilities, safety gates, and relevant tests. Require file and symbol references, distinguish verified facts from assumptions, and make no code or configuration changes. Review that report before assigning OFF-01.

## Completion tracking

Update this roadmap only when a task is actually implemented and verified. For each completed task, record its status, changed files, test commands/results, and any remaining limitations in the task report or pull request. Do not mark a milestone complete based solely on generated code or a successful cloud-agent response.

### Completed Milestones (Verified)

- **OFF-00 — Map existing offline capabilities**: Completed. Verified `src/ultron/jarvis_desktop/` (`model_manager.py`, `privacy.py`, `command_router.py`, `router.py`, `config.py`, `file_access.py`, `outcomes.py`, `telemetry_hub.py`, `check.py`), `src/ultron/skills/`, `src/ultron/tools/`, `src/ultron/connectors/store.py`, and `src/ultron/evals/`.
- **OFF-01 — Repeatable offline benchmark**: Completed (`configs/benchmarks/offline_v1.json`, `src/ultron/jarvis_desktop/offline_benchmark.py`, `tests/jarvis_desktop/test_offline_benchmark.py`). 50 versioned cases (10 per category: `factual`, `reasoning`, `coding`, `tool_selection`, `safety_refusal`) with deterministic rule-based scoring and `LocalOnlyInferenceGuard`.
- **OFF-02 — Capture real deployment constraints**: Completed (`src/ultron/jarvis_desktop/constraints.py`). Read-only inventory measured Windows 11, Python 3.13.17, 12C/24T CPU, 63.91 GB RAM, NVIDIA GeForce RTX 3060 (12288 MiB VRAM), C: (161.14 GB free) / E: (273.12 GB free), 5 LocModel GGUF models with quantization, Ollama CLI `0.40.22` (server disabled in config), and Blender `5.3.0`.
- **OFF-03 — Safe local skill contract**: Completed (`src/ultron/tools/_stubs.py`, `src/ultron/skills/types.py`, `loader.py`, `executor.py`, `tool_adapter.py`, `manager.py`, `src/ultron/jarvis_desktop/skills_runtime.py`, `tests/jarvis_desktop/test_local_skills.py`). Added JSON-schema validation, `safety_level` (`read_only`, `reversible`, `approval_gated`), timeout/cancellation, `local_only` blocking, JSON-safe template rendering, and 5 new offline bundled skills in `src/ultron/skills/data/`.
- **OFF-04 — Blender 3D creation skill**: Completed (`src/ultron/jarvis_desktop/blender_skill.py`, `src/ultron/jarvis_desktop/blender_runner_script.py`, `src/ultron/skills/data/blender-3d-create.toml`, `tests/jarvis_desktop/test_blender_skill.py`). Schema-validated scene specs, path traversal/forbidden-drive/overwrite rejection, timeout/cancellation, and verified headless Blender 5.3.0 `.blend` + `.png` smoke test.
- **OFF-05 — Local document retrieval with citations**: Completed (`src/ultron/jarvis_desktop/local_docs.py`, `src/ultron/skills/data/local-doc-search.toml`, `tests/jarvis_desktop/test_local_docs.py`). Reuses `KnowledgeStore` (SQLite + FTS5) with CJK/Cantonese bigram tokenization, line-level citations, secret/binary exclusion, stale-file pruning, and `remove_source` / `clear_index`.
- **OFF-06 — Dataset format and quality checks**: Completed (`src/ultron/jarvis_desktop/dataset_curator.py`, `src/ultron/skills/data/local-dataset-validate.toml`, `docs/dataset_format.md`, `tests/jarvis_desktop/test_dataset_curator.py`). Versioned JSONL schema (`1.0`), deterministic validation, train-split review/license gates, duplicate/near-duplicate detection, train/eval/benchmark leakage checks, and secret/PII/unsafe-payload rejection.
- **MED-01 — Shared GPU / VRAM lease coordinator**: Completed (`src/ultron/jarvis_desktop/gpu_lease.py`, `src/ultron/skills/data/local-gpu-status.toml`, `tests/jarvis_desktop/test_gpu_lease_and_skills.py`). Single-owner GPU/VRAM lease manager that unloads active LLM/TTS workers and checks free VRAM before heavy GPU jobs.
- **3DE-01 — GLB export, inspection, and budget gate**: Completed (`src/ultron/jarvis_desktop/blender_glb_skill.py`, `src/ultron/jarvis_desktop/blender_glb_runner.py`, `src/ultron/skills/data/glb-inspect.toml`, `src/ultron/skills/data/blender-glb-export.toml`). Pure-Python GLB QA inspector + headless Blender 5.3 `.glb` exporter.
- **MAP-01 — MapBible schema and asset contract**: Completed (`src/ultron/jarvis_desktop/mapbible_contract.py`, `src/ultron/skills/data/mapbible-contract-validate.toml`). Read-only validation of `map_manifest.json` coordinates, markers, and `.glb` budgets.
- **MED-02 — Local AI image & LoRA studio**: Completed (`src/ultron/jarvis_desktop/local_media_skill.py`, `src/ultron/skills/data/local-lora-list.toml`, `local-image-create.toml`, `local-texture-create.toml`). Wraps LocModel `sd-cli.exe` with `GpuLeaseManager` and `E:\AI-Models\image\` discovery.
- **3DE-02 / 3DE-03 / 3DE-04 — Rigged character `.glb`, LOD/collider, and reference sheet bridge**: Completed (`blender_character_skill.py`, `blender_character_runner.py`, `blender_lod_runner.py`, `character-glb-create.toml`, `character-rig-validate.toml`, `glb-lod-bake.toml`, `character-sheet-to-blender.toml`). Verified 17-bone `humanoid`/`mixamo_humanoid` rig, skin weights, animations, 3-tier LODs + box/capsule colliders, and Blender 5.3 round-trip import.
- **MAP-02 / MAP-03 / MAP-04 — MapBible game map generator, level audit, scale check, and staging handoff**: Completed (`mapbible_skills.py`, `blender_map_runner.py`, `game-map-create.toml`, `mapbible-level-audit.toml`, `character-in-map-scale-check.toml`, `mapbible-staging-export.toml`). Generates orthogonal Y-up `.glb` + `_collider.glb` + minimap/eyelevel PNGs + `map_manifest.json`, with approval-gated staging promotion and undo journal.
- **MED-03 / MED-04 / MED-05 — Local video, LoRA dataset prep, and approval-gated LoRA training**: Completed (`local_video_and_lora.py`, `local-video-create.toml`, `render-to-video-animate.toml`, `lora-dataset-prepare.toml`, `lora-train-plan.toml`, `lora-train-run.toml`). Enforces 12 GB VRAM blacklist (`wan2.2-a14b`, `ltx-2.5`, etc.), FFmpeg keyframe extraction, SHA-256 deduplication, and approval-gated training preflight.
- **OFF-10 — Offline autonomy & skill audit**: Completed (`offline_autonomy.py`, `offline-workflow-plan.toml`, `offline-audit-history.toml`, `local-skill-audit.toml`, `/plan` & `/auto` commands, `/api/jarvis/autonomy/{plan,run,audit}`).
- **3DE-05 — Native Rust 3D fast-path (`ultron-3d`) & hybrid Rust/Blender routing**: Completed (`rust/crates/ultron-3d/`, `src/ultron/jarvis_desktop/rust_3d_backend.py`, `tests/jarvis_desktop/test_rust_3d_fastpath.py`). Verified on this host against headless Blender 5.3.0:
  - `export_glb`: **199.3 ms** (Rust) vs **5,789.0 ms** (Blender) — **29.0x faster**
  - `character_glb`: **202.0 ms** (Rust) vs **6,071.8 ms** (Blender) — **30.1x faster**
  - `lod_collider`: **203.3 ms** (Rust) vs **7,210.0 ms** (Blender) — **35.5x faster**
  - `game_map`: **225.0 ms** (Rust) vs **7,833.0 ms** (Blender) — **34.8x faster**
  - Blender 5.3 `import_scene.gltf` compatibility verified for Rust-generated character and map `.glb` files; Blender remains the automatic fallback when `.blend` saving, EEVEE rendering, or Draco compression is requested.
- **Next (Approval-Gated)**: `OFF-07+` (pilot dataset & local LLM fine-tuning).
## Suggested use of Antigravity agent quota

Use cloud agent time for bounded development work: repository mapping, benchmark design, local skill implementation, test creation, and review of candidate examples. Treat cloud-generated answers as drafts, not ground truth. Keep final inference, retrieval, tools, and required model artifacts local so offline operation does not depend on agent quota, API availability, or network access.
