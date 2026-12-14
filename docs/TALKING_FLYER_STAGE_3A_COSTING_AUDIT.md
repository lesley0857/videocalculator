# Talking Flyer Stage 3A: Detailed Operation Costing Audit

**Audit date:** 27 November 2026 (Africa/Lagos)  
**Scope:** Read-only review of the current Django code, the configured project database, relevant tests, and the prior Talking Flyer audit/implementation reports.  
**Changes made:** This report only. No application code, migration, catalogue row, price row, or estimate was changed. No tests, migrations, or generation APIs were run.

## Executive findings

The project already has one authoritative pricing pipeline that can be extended for item-level costing. It resolves active, effective-dated catalogue prices, validates model/tool/route/plan references, evaluates model price formulas, converts supported currencies, and returns incomplete results when required data is unavailable. The `ProductionCostEngine` uses `Decimal`; `CostEstimate` stores append-only input and result snapshots.

The central Stage 3 gap is the boundary between production requirements/selections and the pricing contract. Talking Flyer stores stable visual, voice, audio, scene, and character records, and Stage 2B stores some per-item catalogue selections. The estimate contract and pricing service do not turn those records into separate cost lines. Current costs come from model components assigned to all planned video clips, generic production-tool rows with one aggregate usage quantity per tool, optional `OperationPricing` rows, overheads, and stage assumptions.

The configured database currently has 14 active providers, 12 active offerings, 7 active routes, 16 active model versions, 12 active production tools, 170 effective model price rows, 10 effective tool price rows, 1 effective subscription plan, no operation-price rows, no FX rates, and no saved `CostEstimate` rows. The current active plan is Canva Free and has no numeric included allowance. The Runway credit package is 1 credit for USD 0.01. These gaps mean some valid production choices cannot currently produce a priced result.

**Recommendation:** Keep the catalogue and `ProductionCostEngine`; add a requirement-aware, item-level costing contract and resolve each item through the existing authoritative price services. Store the resolved line and calculation in the immutable estimate snapshot. Do not turn a user-entered stage expense into an override or assume missing information is zero.

## A. Current architecture

### Catalogue and pricing records

- `video_registry.Provider`, `ProviderOffering`, `AccessRoute`, and `Specialty` define provider, product/service, and access relationships. `VideoModel` is provider- and version-specific, with workflow, offering, route, stage, calculator, and capability relationships. A tool does not have a model version; the catalogue has no separate agent or tool-version model.
- `pricing.ModelPricing` supports fixed-per-generation, per-generated-second, credits-per-generation, credits-per-second, and structured formula prices. Records can scope to workflow, access route, configuration, and model version. They carry effective dates, currency, verification/evidence, minimum/increment seconds, and failed-attempt billing policy.
- `pricing.ProductionTool` links a tool to a provider and optional offering and has activities, stage mappings, and calculator mappings. `ProductionToolPricing` supports subscription, usage, and fixed cost types, with monthly-subscription, per-unit, per-1,000-unit, and fixed-project methods. Tool prices have a text unit such as `characters`, `audio_minute`, or `source_audio_minute`.
- `SubscriptionPlan` can include credits or a unit-based allowance, add-on credit terms, allocation assumptions, and commercial-use conditions. `CreditPackage` defines credit quantity and fiat price. `OperationPricing` is a simpler provider/operation-key record supporting fixed, per-unit, or per-second pricing; it is not a replacement for model or tool prices.
- `ExchangeRate` stores dated fiat currency pairs. It does not support CRD conversion.

### Estimate preparation and calculation

`apps/pricing/services.py::prepare_estimate_inputs` is the database boundary. It rejects client-supplied prices and FX, normalizes calculator contracts, selects current effective catalogue rows, validates model/provider/offering/route/plan relationships, and builds pricing/evidence snapshots. The pure calculation layer is `apps/pricing/engines/production_cost.py::ProductionCostEngine`; its main paths calculate model lines, operation lines, tool lines, overheads, stage summaries, contingency, and commercial totals. `apps/pricing/formulae.py` validates and evaluates a bounded formula schema rather than executing arbitrary expressions.

`POST /pricing/api/estimate/` calculates transient estimates unless an authenticated owner supplies an owned active project. `estimate_production_cost` prepares the current catalogue snapshot, calculates the result, and, when requested, saves both in `CostEstimate.inputs` and `.result`. `CostEstimate.save()` rejects changes to an existing snapshot. The owner-scoped detail endpoint returns the stored input/result snapshot rather than recalculating it.

Talking Flyer’s version-1 contract validates the script metadata, narration, and exact ordered clip plan. Every planned clip must be assigned exactly once among model components. Its request also accepts generic `tools`, `operations`, stage labour/expenses, and overheads. The separate `TalkingFlyerProductionRequirements` and child models persist characters, scenes, voices, visual assets, and audio requirements. Stage 2B adds `catalogue_selections` JSON on the requirements record, keyed to visual/voice/audio items, and includes these selections in the saved estimate input. **`prepare_estimate_inputs` does not currently resolve these requirements/selections into cost lines.**

### Current database snapshot

Counts below were read from the configured database on 27 November 2026. The Stage 2A audit supplies the detailed inventory; direct read-only queries confirmed the current counts and stage coverage used here.

| Record | Current count / note |
|---|---:|
| Active providers / offerings / access routes | 14 / 12 / 7 |
| Active model versions / production tools | 16 / 12 |
| Effective model prices / tool prices | 170 / 10 |
| Effective subscription plans | 1: Canva Free, USD 0/month, no numeric allowance |
| Effective operation prices / exchange-rate rows | 0 / 0 |
| Active credit packages | Runway: 1 CRD for USD 0.01 |
| Saved `CostEstimate` rows | 0 in this configured database |

All 170 effective model prices and 10 effective tool prices were reported as officially documented in Stage 2A; all 10 tool-price rows were also directly observed with that verification status. Three recorded USD 0 tool prices are explicit records (DaVinci Resolve Free, Canva Free allocation, and Pexels asset license); they must remain distinct from a missing price.

## B. Five-operation coverage matrix

| Operation / capability | Status | Evidence and limit |
|---|---|---|
| **Script & Creative — user-supplied/manual script has no AI fee** | Already supported | Talking Flyer distinguishes existing/manual/AI-assisted preparation. A non-AI script does not require a scriptwriting tool. |
| AI script model/token/cached-token costing | Partially supported | Claude Sonnet 4.6 has an effective USD formula with input tokens, output tokens, 5-minute and 1-hour cache-write tokens, and cache-read tokens. The formula engine can price these quantities. There is no script-specific model usage item in the Talking Flyer estimate contract, and the script tool itself has no effective tool price. The AI-assisted path requires a selected script tool; an appropriate model formula is not wired as a standalone script line. |
| Translation/creative service costs | Not supported in current data | Tools can carry generic activities/units, but there are no operation-price rows and no requirement-level quantity/selection contract for these services. No provider billing basis should be inferred. |
| **Visual Assets — per-requirement costing** | Not supported | Stage 1 stores assets, shared status, scene associations, character association, and `variation_of`. Stage 2B stores item-level selection JSON. Neither stores output quantity, attempts, billable quantity, or a resolved price line. The estimate service ignores those requirements/selections for cost calculation. |
| Shared/reused versus separate variation | Partially supported | The requirements model distinguishes shared assets and separate variation rows, so identity can be preserved. The current engine does not price asset rows; once implemented, the asset row must be counted once regardless of its scene M2M count, while a separately generated variation is separately billable. |
| Image generation/edit attempts and units | Partially supported | Model formulas and generic tool prices can express generation or unit costs, but no per-asset attempts/quantity flow feeds them. The current stage has Canva and Pexels tools with effective prices and GPT Image 1.5 with effective model pricing; those choices are not converted into asset cost lines. |
| **Voice & Audio — per voice/audio requirement** | Not supported | `FlyerVoice` and `FlyerAudioRequirement` hold the user’s requirements, and Stage 2B selection JSON can associate options. The estimate pipeline does not calculate those selected rows independently. Generic tool usage can be entered once per tool, not per voice/audio item. |
| Voice/audio units | Partially supported | Existing tool prices include TTS per 1,000 characters, music/sound/voice tools per audio minute, and dubbing per source-audio minute. The unit is recorded, but no item-aware mapping derives or validates the quantity from each requirement. No generic operation price is configured. |
| Native model audio without duplicate external fee | Partially supported | Talking Flyer UI checks the selected model’s verified `audio_mode` configuration for native audio. The Video Generation contract/service also checks native audio against model capability. The invariant needs to be preserved when adding separate audio line items; there is no per-item audio cost ledger yet. |
| **Video & Clips — clip assignment and model price** | Already supported | Clip planner output is validated; each clip sequence is assigned exactly once. The component includes the model version, workflow, route, plan, verified configuration, selected price, and exact clip durations. Current model pricing supports fixed generations, per-second, credit, and formula methods. |
| Minimums/increments, retries, and actual attempts | Partially supported | Per-second billing applies model minimums and rounds up to the configured increment. Expected retries and optional actual/successful/failed attempt counts are supported, with price-specific failed-attempt treatment. For heterogeneous exact clip durations, retry pricing uses an average duration; actual failed attempts cannot be assigned to individual clips, and some exact-duration/observed-attempt combinations are rejected because failed clip IDs are absent. |
| Subscription/credit allowance and PAYG | Partially supported | Model credit lines accept a selected plan, user-supplied remaining credits, credit packages/add-on prices, and a global marginal-cash or allocated-economic basis. PAYG price rows are used directly. The configured database currently has no effective model plan with numeric credits, no FX rates, and only one Runway credit package. Remaining balances are assumptions, not platform-tracked account balances. |
| **Editing & Finishing — selected service pricing** | Partially supported | The user selects individual catalogue tools, and the engine omits unselected tools. A selected tool can use subscription allocation and one aggregate usage quantity. Current editing-stage inventory has five tools, four with effective tool-price rows; CapCut has no price. There is no per-edit-service record/quantity in the Talking Flyer breakdown and no effective `OperationPricing` row. |
| Service-specific quantities/attempts | Not supported | The engine’s tool quantity is generic to a tool row, not mapped to an individual caption, transcription, cleanup, dub, lip-sync, or upscale task. Do not assume minutes, characters, per-file, or per-generation units unless the selected price record states the unit. |

### Operation inventory observed

| Stage | Active mapped tools / effective tool prices | Active mapped models / versions with an effective price |
|---|---|---|
| Script & Creative | 1 / 0 (Claude API Scriptwriting is missing a tool price) | 1 / 1 (Claude Sonnet 4.6; formula price) |
| Visual Assets | 2 / 2 | 1 / 1 (GPT Image 1.5) |
| Voice & Audio | 6 / 6 | 2 / 2 (Scribe v2 and GPT Realtime 2.1) |
| Video & Clips | 0 | 12 / 11 (Gemini Omni Flash has no effective price) |
| Editing & Finishing | 5 / 4 (CapCut is missing a tool price) | 1 / 1 (Scribe v2) |

“Effective price” means an active, effective-dated row; it does not establish that its unit is comparable to another option or that the required quantity is known. The current catalogue has no `OperationPricing` records and no FX rows. The model-price row count per model can exceed one because prices differ by route, workflow, configuration, or effective record.

## C. Pricing engine capabilities and gaps

### Capabilities to reuse

1. **Pricing methods and units.** Model pricing supports generation, generated second, credit generation, credit second, and structured formulas. Formula components can use declared quantity keys, per-attempt behavior, minimum/maximum quantities, increments, caps, billing units, and a minimum charge. The test formula supports token/image/audio/video/credit units. Tool pricing supports monthly subscription allocation, per unit, per 1,000 units, and fixed project. Operation pricing supports fixed, per unit, and per second. Overheads have their own unit methods.
2. **Price relationships.** Model price is version-specific and optionally workflow/route/configuration-specific. Tool price references a `ProductionTool` and optional canonical plan. Operation price references an operation key and optional provider, but not a particular requirement or offering. Provider/offering/route/plan validation is performed when applicable.
3. **Effective dates and verification.** Current estimate preparation filters inactive and out-of-period price rows at the estimate’s `as_of`. Pricing scopes are application-immutable; revised prices are new effective-dated rows. Snapshots include evidence and verification status. Unknown failed-attempt billing is not silently treated as free or billable.
4. **Currency and missing information.** Currency is stored per price. `CRD` is reserved for credit prices; exchange rates apply only to fiat. The engine accepts a direct or inverse currency pair, enforces a 7-day maximum age, and reports missing/stale conversion rather than inventing a rate. With zero FX rows, different-currency totals are incomplete.
5. **Precision and rounding.** Model/tool rates use `DecimalField` and formulas parse decimal-safe input. Floats and booleans are rejected for many monetary/quantity inputs. Formula rounding can be none, ceiling, or half-up for declared increments. Model per-second billing applies minimum seconds then ceiling increments. Credit package/add-on purchases round package count up. Monetary result strings are rounded to cents with `ROUND_HALF_UP`; sub-calculations retain Decimal precision before output formatting.
6. **Attempt accounting.** Model and operation lines accept either expected request/retry assumptions or actual/successful/failed attempt counts. Counts must reconcile. Billing follows the price record’s failed-attempt setting; unknown policy yields missing information for failures. Tool-price rows do not have corresponding attempt-count handling.

### Targeted changes needed

- The most important gap is not a new formula language. It is a canonical per-item input/resolution structure that maps one production requirement to its model/tool/operation price, exact quantity/unit, attempts, allowance, and resolved result. Current `production_requirements` and `catalogue_selections` are retained in the request/snapshot but do not enter `prepare_estimate_inputs`’s calculation lines.
- Formula-backed model prices need a safe non-video component path. Today `components` carry video-like duration/request semantics, and Talking Flyer’s component contract additionally allocates every planned clip. That is a poor contract for one script token-usage line or an image/audio formula. Reuse `ModelPricing` and `calculate_formula`, but add a typed item-cost dispatcher in the current pricing service/engine rather than pretending those items are video clips.
- A service-specific operation selection should resolve an existing `ProductionToolPricing` or `OperationPricing` row by item, provider, effective date, and exact billing unit. The current optional operations are keyed only by `operation_key`; the database has none. `ProductionToolPricing.CostType.FIXED` exists, but the current selection path resolves subscription and usage records; fixed-project is handled as a usage method. Do not assume all enum combinations are currently reachable.
- Tool allowance state should be explicit and unit-compatible. Current code subtracts an entered `included_allowance_remaining` from aggregate tool usage; a configured allowance with a different unit is not a safe subtraction. Store the unit and source of each allowance and reject incompatible quantities.
- Extend reporting to provide per-item known cost, incomplete reason, verification/evidence, original currency, FX record, allowance used, billable quantity, retry treatment, and (where relevant) separate economic and cash amounts. Retain existing operation totals as rollups of lines.

## D. Data model recommendations

Use the current requirement rows as the item identity. Do not create a second provider/catalogue/pricing registry or copy prices into mutable requirement rows.

1. Add one normalized `FlyerItemCost` (or similarly named) record per costed item, linked to `TalkingFlyerProductionRequirements` and to the appropriate visual asset, voice, audio requirement, or stable script/service item identifier. Keep `FlyerVisualAsset` identity as the unit of shared reuse; do not make a row per associated scene. A variation row gets its own cost line. Video remains keyed to clip sequence(s) under the existing component contract.
2. Persist selection references to the existing provider/offering/route/plan/model version/tool and selected price record where applicable. Use nullable typed foreign keys or a carefully validated typed reference; avoid trusting JSON labels/price values. Enforce that each item’s selected model/tool and plan/route all resolve to one active, compatible catalogue selection at recalculation time.
3. Store user assumptions on the cost item: required output quantity, pricing quantity, unit, planned/actual attempt counts, successful/failed counts, remaining allowance and its source/unit. Mark whether an amount/quantity is user-estimated, provider-reported, or calculated. Do not imply observed usage when the user entered the value.
4. Keep the resolved catalogue price, formula definition, evidence, currency, FX record, billable quantities, result, and completeness reason in `CostEstimate.inputs['resolved_snapshot']` and the corresponding result line. If a separate persisted working estimate is needed, its resolved values must still be copied into the immutable `CostEstimate` when saved.
5. Add overrides only as a separate layer on the item: baseline catalogue estimate/snapshot; optional manual amount and currency; reason; effective amount and conversion basis; and an explicit restore-catalogue action. An override must not overwrite the selected catalogue record or baseline result. Existing stage expenses are additive user estimates and are not overrides.

## E. Recommended costing rules by operation

These are implementation rules, not provider-price assumptions. The selected effective catalogue record supplies the method, rate, unit, minimums, increments, formula, and failure policy.

### Script & Creative

- Existing/user-supplied and manually written scripts produce no AI writing line unless another selected service is separately costed.
- For AI-assisted work, record each selected model/tool request against a script item. For Claude’s existing formula, supply actual or explicitly estimated input tokens, output tokens, cache-write token categories, and cache-read tokens. Do not substitute word count for token count or assume cached-token quantities.
- Multiply per-attempt only when the selected formula says so. Keep translation/refinement as separate activity lines if the catalogue price distinguishes them. The current missing Claude script-tool price must remain incomplete if the user selects that tool without an applicable model price path.

### Visual Assets

- Price one logical asset record once, regardless of how many scenes reference it. Count its requested outputs/attempts using the configured price unit. A separately generated scene-specific variation is a separate item because it has a separate asset ID/`variation_of` relation.
- Use the chosen model’s fixed generation or formula method and required settings for generation. For stock licensing/editing, use the tool’s recorded unit. Distinguish “already exists”/manual sourcing from a requested new generation so no generation is assumed for existing assets.
- Capture requested quantity, completed outputs, billable attempts, and failed-attempt treatment. Do not infer regeneration from scene reuse or image count from the number of scenes.

### Voice & Audio

- Cost voice/narration, music, sound effect, dubbing, conversion, and cleanup as distinct item lines where they are distinct requirements. Use the catalogue unit exactly: currently, for example, TTS is priced per 1,000 characters, some audio tools per audio minute, and dubbing per source-audio minute.
- Use character counts, source/output duration, track/generation count, or other units only when the selected price record requires them. Record attempts when the price has an attempt policy; tool pricing currently has none.
- If a selected video model has a verified, selected native-audio capability, mark that audio as included in that model line and suppress the duplicate external generation line for that same audio output. Separate music/sound/editing remains independently selectable when it is not included.

### Video & Clips

- Preserve the existing clip planner, per-clip model assignment, exact clip durations, model version/workflow/route/configuration, and price selection. For fixed-per-generation pricing count generation requests; for per-second prices apply each clip’s minimum and increment independently.
- Keep actual attempts and expected retry allowances distinct. For actual failed attempts, capture which clip failed (or its billable duration) before applying per-second pricing; current average-duration retry treatment is only a coarse estimate for heterogeneous clips.
- Formula quantity semantics must be explicit: e.g. generated seconds per attempt versus total generated seconds. Avoid assuming an average duration is equivalent for nonlinear formula components. Apply credit balances/plan allotments and add-on or package quantities using the current credit logic; expose the result as assumptions where account balances are user-supplied.

### Editing & Finishing

- Create a separate line only for a selected editing service. Select the exact configured tool/operation price and collect its stated units (e.g. source-audio minutes for the current dubbing record). Do not calculate a service from the mere presence of a video clip or asset.
- If no price exists for a selected service, keep the line visible and incomplete. Do not map CapCut, captions, subtitles, enhancement, upscaling, or any other service to a guessed unit or an unrelated operation-price key.

## F. Subscription and cash-cost treatment

The engine already distinguishes several useful concepts:

- For a production-tool subscription, it allocates a monthly cost by expected projects, expected hours, or a manual allocation. The allocated amount is economic project cost. The full plan cash price is added only when `subscription_purchased_for_project` is selected.
- For tool usage, configured/entered included allowance is subtracted from quantity; usage beyond it is charged at the selected usage rate. PAYG usage contributes to economic cost and cash expenditure.
- For model credits, `credit_cost_basis` supports marginal cash or allocated-economic cost. A plan can allocate subscription value over its included credits, while remaining credits and add-on/package prices determine incremental cash. The current balance is request-supplied, not linked to a user’s provider account.
- Results report `allocated_subscription_cost` and `additional_cash_expenditure`/`cash_expenditure` separately. A subscription allocation should not be described as a new purchase.

Gaps to address with per-item costing:

- Current subscription allocation and allowance are at tool/plan aggregate level, not item level. Allocation must be computed once per actual plan/estimate, then apportioned across applicable items without charging the full plan multiple times.
- Allowance unit, period, rollover/expiry, and remaining balance need a validated source. The only current plan (Canva Free) has no numeric included allowance, so its zero monthly price must not be treated as unlimited included use.
- Distinguish plan allocation, in-plan consumption, and additional usage. Separate the full cash price only if the estimate explicitly assumes a new purchase. Do not count both a full plan purchase and allocated project share as two economic costs.
- FX conversion of either economic or cash components must use the same stored effective FX snapshot and expose missing conversion where none exists.

## G. Estimate snapshot and historical integrity

Historical integrity is structurally strong: `CostEstimate` is append-only at the model layer, its inputs include a resolved catalogue/pricing/FX snapshot, result lines include price/evidence details, and the owner-scoped detail endpoint returns the stored snapshots without resolving current rows. Tests cover saving an estimate and reading the same snapshot after a price is deactivated. Reopening a saved estimate for a new calculation is intentionally different: it restores prior input as a starting point and resolves current active catalogue/prices on recalculation; the prior estimate remains unchanged.

Risks and limits:

- The configured database has no `CostEstimate` rows at audit time, so there are no live historical examples to inspect; preservation is supported by model/service/test behavior.
- Stage 2B’s raw production requirements and `catalogue_selections` are retained in saved input, but they are not resolved into `resolved_snapshot` cost lines. They therefore do not yet preserve billable item quantities or a price calculation per asset/voice/audio item.
- Current cost lines preserve price evidence and formula snapshots, but a future per-item design must also preserve the original quantity source, allowance/attempt assumptions, item identity, and override baseline. Otherwise an old input could be ambiguous even if its final total is immutable.
- `CostEstimate.save()` immutability is application-level; direct SQL or bulk updates can bypass model save validation. Admin disallows ordinary edits. This is a known database-integrity boundary, not a reason to recompute historical estimates.
- Estimate reuse should never overwrite the original estimate or mutate its resolved price snapshot. It should create a new estimate after validating the current catalogue.

## H. Recommended Stage 3 implementation sequence

### 3B — Define item costing contract and resolver

**Depends on:** this audit and the existing Stage 2B item/selection identities.  
**Acceptance:** A typed contract carries item type/ID, selected catalogue IDs, stage, declared billing quantities/units, quantity source, attempts, and allowance assumptions. Server rejects foreign requirement IDs, stale/inactive catalogue rows, incompatible routes/plans, and unit mismatches. No client rate/currency is trusted. Existing video component payload remains valid.

### 3C — Script, visual, voice, audio item cost lines

**Depends on:** 3B.  
**Acceptance:** Separate priced/incomplete lines for each selected item; existing/manual script with no AI charge; token and cache-token formulas use explicit values; shared assets price once; separate variations price independently; audio units are item-specific; verified native audio cannot create a duplicate audio line. Missing prices remain incomplete, not zero.

### 3D — Video attempt precision and subscription allocation

**Depends on:** 3B; preserve current clip planner and component logic.  
**Acceptance:** Exact per-clip model/version/configuration and billable duration continue to pass regression tests. Actual failures can be mapped to their clip/duration for retries; formulas document per-request/per-attempt quantities. Plan allowance and incremental cash are separate, and a shared plan allocation is not duplicated across lines.

### 3E — Editing service lines and overrides

**Depends on:** 3B plus operation-specific units supported by configured records.  
**Acceptance:** Only selected services produce lines; the line quantity equals the selected record’s unit; missing service prices remain incomplete. If overrides are authorized for implementation, each stores baseline catalogue result, manual value/currency/reason, effective value, and a restore-baseline action.

### 3F — Snapshot, estimate UI, and acceptance hardening

**Depends on:** 3C–3E.  
**Acceptance:** Saved estimates contain every item’s catalogue and price/evidence snapshots, quantities, units, attempts/allowance, FX, economic cost, cash cost, and override data where enabled. Historical detail is immutable; recalculation creates a new estimate using current catalogue. Test shared-asset deduplication, mixed providers, missing/unverified pricing, FX gaps, ownership, and old snapshots. Run desktop/mobile browser acceptance and retain screenshots; separately confirm Video Generation regressions.

## Inspection and verification record

### Files inspected

- Documentation: `docs/TALKING_FLYER_STAGE_2A_CATALOGUE_AUDIT.md`, `docs/TALKING_FLYER_OPERATION_LEVEL_COSTING_COMPLETION_REPORT.md`, `docs/DOMAIN_CONTRACTS.md`, and `docs/VIDEO_GENERATION_CUSTOMER_WORKFLOW.md`.
- Pricing: `apps/pricing/models.py`, `contracts.py`, `formulae.py`, `services.py`, `production_workflow.py`, `engines/production_cost.py`, `views.py`, `urls.py`.
- Catalogue: `apps/video_registry/models.py`, `services.py`, `views.py`, `urls.py`.
- Talking Flyer: `apps/calculators/models.py`, `services/production_requirements.py`, `views.py`, `urls.py`, `templates/calculators/talking_flyer.html`, `static/js/talking_flyer.js`, `static/css/talking_flyer.css`, and `apps/calculators/services/clip_planning.py` / `engines/clip_planning.py`.
- Persistence/tests: `apps/workspace/views.py`, `apps/workspace/models.py`, `apps/pricing/tests/test_cost_engine.py`, `test_formulae.py`, `test_pricing_api_models.py`, `test_video_generation_customer.py`, `apps/calculators/tests/test_talking_flyer_customer.py`, and workspace estimate tests.
- Configured database: read-only counts for providers, offerings, routes, model/tool records and effective prices, plans, operation prices, FX, credit packages, and saved estimates.

### Read-only checks

- Read the current implementation and reports; inspected the pre-existing dirty worktree before writing the audit.
- Read-only Django shell queries confirmed the database counts and operation coverage above. One exploratory query using SQLite’s unsupported JSON `contains` lookup failed before returning its second result; it was read-only and made no database change. Equivalent Python-side filtering was used for the stage coverage query.
- No migrations, tests, browser flows, or application endpoints with write behavior were run. No catalogue/price/estimate mutation was performed.
- Only `docs/TALKING_FLYER_STAGE_3A_COSTING_AUDIT.md` was created by this audit. Pre-existing uncommitted files were left untouched.
