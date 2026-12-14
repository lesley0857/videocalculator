# Talking Flyer Guided Production Planner — Audit and Implementation Plan

**Audit date:** 30 November 2026 (Africa/Lagos)  
**Scope:** Source-based review of the current Talking Flyer journey, catalogue and price APIs, requirement storage, estimate pipeline, saved snapshots and relevant tests. This is the Stage A deliverable for the guided-planner project.

## Executive assessment

Talking Flyer already has a sound foundation: an editable script and narration planner, saved scene/character/voice/asset/audio requirements, stage-filtered catalogue APIs, a server-side Decimal cost engine, operation panels, an item-selection resolver, immutable estimate snapshots, and final commercial totals. Preserve these systems.

The product journey is still incomplete. The catalogue comparison panel is a discovery list, not a requirement-normalized estimate comparison. Item selection does not select a particular effective price when multiple prices apply. Stage 3B resolves catalogue evidence for assets/voices/audio, but most item quantities and resulting prices do not flow into operation totals. Tools are selected and costed at aggregate-operation level. The current project therefore cannot yet answer, for every individual production requirement, which eligible options meet it and what each option will cost.

The prior Script & Creative stage has a dedicated writing model path and separates historical estimates from future refinement. It remains a user-entered estimate planner: it does not generate a script, and the current catalogue only has one stage-mapped priced writing model. Several desired customer inputs and stage totals exist, but the broader project request includes removing token details from primary UI and offering service alternatives where the catalogue has them.

No application changes were made as part of this audit stage. The implementation sequence below is the controlled next work plan; no provider data or pricing is inferred from gaps.

## Existing functionality to preserve

- `TalkingFlyerProductionRequirements`, `FlyerCharacter`, `FlyerScene`, `FlyerVoice`, `FlyerVisualAsset` and `FlyerAudioRequirement` store editable requirements and their relationships. A shared asset is one row linked to multiple scenes; a variation is a distinct row linked to its parent.
- The requirements API saves session or owner-scoped data and item selections. Existing narration timing and clip planning are server-backed. The calculator makes no production or generation API calls.
- `StageCatalogueView` and the stage-filtered model APIs retrieve active, stage/calculator-mapped catalogue rows, including incomplete-price choices. Video model selection preserves provider, offering, route, plan, configuration, model version and exact clip sequence assignments.
- `resolve_talking_flyer_item_costs` validates item/catalogue relationships and snapshots price evidence, selection, quantities, attempts and allowance assumptions. It deliberately does not calculate complete asset/voice/audio item totals.
- `ProductionCostEngine` and the estimate service resolve effective catalogue prices server-side, use Decimal arithmetic, calculate tool allocations, operation rows, stage costs, overheads, contingency, commercial totals, and immutable input/result snapshots.
- Existing per-operation panels request an estimate from the server and require a current estimate/review before continuing. Script historical and planned refinement amounts are separate; project totals exclude future refinement.
- Existing Video Generation Calculator routes, scene selection, estimate contracts, and customer tests must remain unchanged.

## Verified gaps and root causes

| Area | Actual current behavior | Gap / cause |
|---|---|---|
| Idea-to-script journey | Script text is user supplied; brief, prompt, title and revision assumptions can be recorded. The UI explicitly says it does not generate scripts or call AI services. | “I have an idea” is not a structured guided script-development path. Do not add model execution; provide planning inputs and estimate the user-selected service only. |
| Script service comparison | Dedicated script model cascade and stage-mapped tool comparison exist. | Only one active priced model is mapped to this stage; the Claude script tool has no price; inactive subscription plans cannot be chosen. No fair multi-provider priced comparison is possible with current records. |
| Production requirements/storyboard | Editable characters, scenes, voices, visual assets and audio requirements are stored and shown across stages. | Actions, per-scene duration, structured product/prop distinction and automatic script-derived suggestions are not fully modeled. User must currently enter and confirm the breakdown manually. |
| Requirement comparison UI | Each saved asset/voice/audio record has a “Compare catalogue options” panel. It lists mapped tools and, for assets only, route/model entries. | The list shows recorded rates and capabilities, not requirement-specific estimated cost, normalized units, allowance effect or limitations. Voice/audio models are omitted; tool filters are broad rather than item-specific. |
| Price selection | The comparison button can save a model/tool identity and route to an item. | The selection payload omits an explicit pricing-record choice and subscription plan. Multiple effective prices therefore resolve as ambiguous/incomplete; the primary card does not compare plan/API alternatives. |
| Item-level cost | Stage 3B resolves an item and the operation panel can show its selection, known price evidence and incomplete reason. | Resolver does not calculate image/audio/model formula quantities or add per-item cost to the engine. Some exact-matching tool totals can cover an item, but this does not cover general mixed providers or different selections per item. |
| Aggregate tool cost | Tool selections support subscription, usage, and a single generic quantity per tool. | Multiple items using one tool are aggregated; the same tool cannot cleanly represent different routes/plans/prices or separate item assumptions. Item-level and aggregate lines require a shared allocation/deduplication contract. |
| Video comparison | Catalogue model cards show current model/version, route and price metadata; selected clips are assigned to models and server-estimated. | Alternatives are not calculated against the planned clips in a side-by-side option comparison. Capability normalization and differences such as reference charges, audio, retries and route coverage remain critical. |
| Voice/audio comparison | Operation tools and service prices exist; native audio selection is guarded against duplicate external narration charges. | Saved voice/audio requirements do not yet produce independently priced, duration/character-based lines. One operation-wide choice is insufficient for per-voice and per-audio alternatives. |
| Editing | Mapped tool cards, subscription/usage prices and operation estimate panel exist. | Selection/quantity is per tool, not per specific editing task. Catalogue gaps remain incomplete. |
| Subscription UX | Existing allocation engine distinguishes economic allocation and cash if purchased; active plan data can be selected where supported. | Main tool UI asks for technical allocation inputs. Plans/allowances and item usage are not normalized into clear customer-facing comparisons. No active writing subscription exists in the current dataset. |
| Final project total | Existing commercial summary computes production cost, overhead, contingency, selling price, profit and margin. | It can only consolidate lines currently reaching the engine. Requirement-level lines not charged by the engine cannot appear in its total; line-to-stage reconciliation needs acceptance coverage. |
| Catalogue coverage | Research importer and evidence-aware price models exist. | Catalogue audit identifies missing prices and relationships; market coverage is not exhaustive. Active alternatives must be sourced, eligibility-mapped and evidenced before they can appear as priced choices. |

## Catalogue research baseline and gaps

The source audit and Stage 2A/Task 020 reports identify current active stage records, but they are not a complete market survey. In particular:

- Script & Creative: Claude Sonnet 4.6 has one effective formula price; Claude API Scriptwriting has no effective price. Claude Pro and ChatGPT Plus are inactive. Other writing offerings are not mapped to this stage with active models/tools.
- Visual Assets: current stage has GPT Image 1.5 and priced Canva/Pexels tools, but the item resolver needs actual quantity, variation and attempt assumptions before it can calculate comparable project estimates.
- Voice & Audio: mapped voice/audio catalogue rows exist, with tool price units such as characters or audio minutes. Item duration/text is not yet consistently transformed to the exact selected price unit. Do not infer those conversions.
- Video: active route/model rows include incomplete and partially verified prices. Some are aggregator routes; a route price must not be presented as a direct provider price. Reference/input charges or endpoint constraints may be absent from a simplified formula.
- Editing: most current tools have prices, while CapCut lacks an effective price. Existing free records and allowances have terms; zero price does not mean unrestricted use.
- Plans, operations and FX: the Stage 2A audit reports no eligible script subscription route, no operation-price rows and no FX records. The only effective canonical plan is Canva Free without a numeric allowance. Unknown allowance is not unlimited; foreign currency totals remain incomplete without a current FX row.

No records should be activated or added without appropriate sources, checked dates, route eligibility and pricing/capability evidence. A separate gap report should be updated as verified research becomes available.

## Staged implementation plan and exit tests

Each stage is independently testable. Do not start the next stage until its listed checks pass. Existing broad suite and Video Generation regressions remain required at project milestones.

### Stage A — Audit and plan (this stage)

Deliver this report with source-based inventory, preservation boundaries, root causes and stage gates. **Exit:** current source paths and known catalogue gaps are documented; no unsupported feature claim or invented data is used.

### Stage B — Catalogue comparison contracts and customer-facing comparison cards

1. Define an additive comparison response that includes provider vs access provider, offering, route, model/tool/version, applicable effective prices, plan terms/allowance, verification/evidence, capabilities and missing fields.
2. For each requirement type, filter alternatives by actual activity/specialty/stage and display options with advanced details collapsed. Include multiple options even if some prices are incomplete; never rank unlike units as cheapest.
3. Let each selection capture the exact route, plan and price record where applicable; validate the same relationships on the server. Keep the existing cascade and Video Generation API behavior.
4. Add tests for item-specific filters, multi-provider options, price ambiguity, inactive/stale choices, cross-provider API routes and incomplete options.
**Exit:** eligible alternatives are visible and selectable from the source catalogue; invalid combinations are rejected; incomplete choices remain explicit.

### Stage C — Script & Creative simplification and comparison

1. Make the initial journey clear for “I have an idea” versus “I already have a script,” without adding generation APIs. Capture objective, audience, message, style and duration as structured brief fields while preserving existing data.
2. Keep token quantities/formula mechanics behind expandable advanced details; show plain-language revision/usage assumptions.
3. Display service, access route, API/plan economics, historical estimate, future refinement and current operation total separately.
4. Test idea-only/manual/existing/AI-assisted scripts, revision rounds, incomplete and explicit zero, subscription vs API, estimate snapshots and historical reopen. Existing Stage C costing is a baseline, not proof of all requirements.
**Exit:** user can compare available writing options and review distinct historical/future costs before proceeding.

### Stage D — Storyboard and requirements usability

Preserve current records and relationships. Improve only concrete usability gaps: optional guided checklist, scene action/duration and editable suggestions if supported. Suggestions must not silently mutate confirmed records. Test preservation of shared assets, variations, voices and audio through edits/saves.
**Exit:** storyboard edits round-trip without data loss and provide explicit item identities for later estimates.

### Stage E — Visual Assets and Voice & Audio item costing

1. Derive or collect units only when the selected authoritative price explicitly supports them (image count/attempts, text characters, audio minutes, etc.). Keep unknown conversions incomplete.
2. Calculate every item through existing price services/engine; one shared asset identity charged once, each distinct variation counted separately.
3. Distinguish native video audio from external audio; apportion shared subscription allocation once and reconcile cash vs economic cost.
4. Show item/operation totals before advancing and reconcile the same lines in saved final results.
**Exit:** each selected item has a priced or explicitly incomplete line, with no duplicate shared/native charges.

### Stage F — Video & Clips comparison

Use the exact planned clip sequences, durations, model configuration, routes, selected prices, retry policy and catalogue capabilities to estimate alternatives. Surface unsupported requirements and omitted charges. Keep clips independently assignable to different models. Do not call generation APIs.
**Exit:** per-option and per-clip estimates use the same inputs and server pricing; incomplete options are not ranked as cheap.

### Stage G — Editing & Finishing item costing

Add task-specific quantities only for registered tool price units and charge only selected services. Preserve subscription allocation and incomplete CapCut/other records. Test mixed services and deduplication.
**Exit:** editing lines map to selected, priced or explicitly incomplete operations and reconcile with the stage total.

### Stage H — Consolidated commercial budget

Reconcile each operation's cost lines to production total, then apply overhead, contingency and selling-price assumptions once. Add alternative configuration comparison by creating separate transient estimate payloads using the existing server engine; do not mutate a saved estimate. Test currency/FX incompleteness, cash/economic subscriptions, historical snapshot reopening, and no double-counting.
**Exit:** operation rollups equal consolidated production cost; commercial calculations remain isolated from provider prices; historical snapshots remain unchanged.

## Cross-stage verification

At each stage run focused tests, Python compilation for changed modules, JavaScript syntax checks, and `git diff --check`. At integration milestones run the full Django suite, `manage.py check`, `makemigrations --check --dry-run`, and Video Generation regression tests. Perform browser acceptance only if a browser tool is available. Preserve all existing uncommitted workspace changes and do not deploy or push.
