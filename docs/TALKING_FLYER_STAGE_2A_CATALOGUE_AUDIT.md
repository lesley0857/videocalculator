# Talking Flyer Stage 2A — AI Production Catalogue Coverage and Retrieval Audit

**Audit date:** 26 November 2026 (Africa/Lagos)  
**Scope:** Read-only inspection of the existing Django catalogue, database, APIs, and Talking Flyer selection code. Counts below are from the configured project database at audit time. No catalogue rows or application code were changed for this audit.

## Executive findings

The project has a useful, database-backed catalogue foundation and an active cascade for video-model selection. It is not yet sufficient for the Stage 2B per-production-item selector and comparison experience.

- The database contains 14 active providers, 12 active offerings, 7 active API routes, 17 model/version rows (16 active, 1 retired), 12 active production tools, 5 subscription plans (1 currently effective), 184 model prices (170 currently effective), 10 effective production-tool prices, one credit package, no operation prices, and no FX rates.
- The five stage catalogue API requests all return HTTP 200. Its usable Stage 2A rows are: Script 1 tool + 1 model; Visual Assets 2 tools + 1 model; Voice & Audio 6 tools + 2 models; Video & Clips 12 models; Editing & Finishing 5 tools + 1 model.
- The live video cascade supports provider → offering → route → optional plan → model/version and filters active records. However, cross-provider models offered through Runway are returned with the model maker's provider slug, while the frontend requests their capabilities using the selected platform provider slug. For the existing Alibaba Wan 3 via Runway Dev record, that request returns 404; using the model maker slug returns 200.
- The music/sound specialty is active and has a provider association, but has zero offerings. Its provider cascade therefore returns zero providers. The stage catalogue still exposes the ElevenLabs music and sound tools through stage mappings, so the two retrieval paths disagree.
- Missing prices are not filtered out of the stage catalogue. This is appropriate for transparency, but the stage-level `coverage_status` means only “some catalogue row exists”; it does not mean that the stage has a priced, comparable option.
- The current Talking Flyer operation panels are cost summaries, not per-item catalogue selectors. Stage 2B needs item-level selection data and request contracts, while retaining estimate snapshots and the existing clip-to-video-model path.

## A. Existing architecture

### Catalogue models and relationships

| Entity | Django model | Important relationships and fields |
|---|---|---|
| Provider | `video_registry.Provider` | Unique name/slug, status, website/documentation/support URLs, many-to-many `specialties`. |
| Specialty | `video_registry.Specialty` | Active flag, slug, display order; linked to providers and offerings. |
| Offering/product/service | `video_registry.ProviderOffering` | Foreign key to provider, offering type (`product`, `api`, `software`, `other`), active flag, many-to-many specialties. Unique provider/slug. |
| Access route | `video_registry.AccessRoute` | Foreign key to offering; route type (`subscription`, `api`, `credits`, `other`), pricing method, optional subscription-plan FK, many-to-many model versions. |
| Model/version | `video_registry.VideoModel` | One provider-owned model version per row; provider FK, version, status, verification status, workflows, offerings, `production_stages`, `calculator_types`. |
| Model capabilities/evidence | `video_registry.Capability`, `Evidence` | Capabilities are model/workflow scoped and expose status, values, limits, constraints; evidence records status, class, URL, title, and verification time. |
| Non-model tools/services | `pricing.ProductionTool` | Provider FK, optional offering FK, kind, supported activities, production stages, calculator types, active flag. There is no separate Agent or ToolVersion model. |
| Model prices | `pricing.ModelPricing` | Model FK, optional workflow and route FKs, method/unit/rate or formula, currency, configuration, minimum/increment, effective interval, verification/evidence. |
| Tool prices | `pricing.ProductionToolPricing` | Tool FK, optional canonical subscription-plan FK, cost type, method, rate/currency/unit, included quantity, allocation method, effective interval, verification/evidence. |
| Subscription plans | `pricing.SubscriptionPlan` | Provider FK, optional offering FK, period/price, credits and optional included quantity/unit, add-on credit quantity/price, structured terms, active/effective and verification fields. |
| Credit packages | `pricing.CreditPackage` | Provider, quantity/price/currency, effective dates and evidence. Used by credit-denominated model prices. |
| Operation/service prices | `pricing.OperationPricing` | Optional provider and an operation key with method/rate/unit/evidence. This table is empty in the current database. |
| Currency conversion | `pricing.ExchangeRate` | Effective-dated fiat pair, rate, source and verification. This table is empty in the current database. |

The shared production-stage taxonomy is in `apps/pricing/production_workflow.py`. It contains six IDs, including `project_cost_assumptions`; the five audited production operations are script, visual assets, voice/audio, video, and editing.

### Pricing and estimate services

`apps/pricing/services.py` supplies the active/effective-date filtering, catalogue validation, model/tool/plan snapshots, FX retrieval, estimate preparation, and the production-cost engine. `ModelPricing` supports fixed-generation, per-second, credit, and structured-formula prices. `ProductionToolPricing` supports subscription, per-unit, per-1000-unit, and fixed-project prices.

`/pricing/api/estimate/` is a POST calculation endpoint, not a browse endpoint. It validates identifiers against active/current records and returns a cost result, stage summaries, warnings/missing information, and an incomplete response (HTTP 422) when pricing cannot be resolved. When a project is supplied by an authenticated user it may save an immutable `CostEstimate` input/result snapshot. `/pricing/api/estimates/<id>/` retrieves the saved snapshot with ownership checks.

### Existing video-model cascade

The reference cascade is implemented in `templates/calculators/talking_flyer.html`, `static/js/talking_flyer.js`, `apps/video_registry/views.py`, and `apps/video_registry/services.py`:

1. Active specialty selection calls `/api/video-registry/specialties/<specialty>/providers/`.
2. Provider selection calls `/api/video-registry/offerings/?specialty=…&provider=…`.
3. Offering selection calls `/api/video-registry/access-routes/?specialty=…&offering=…` and `/api/video-registry/plans/?specialty=…&offering=…`.
4. Route and offering selection filter `/api/video-registry/models/` by provider, offering, route, stage and calculator type.
5. Model selection calls `/api/video-registry/models/<provider>/<model>/capabilities/?version=…` and `/pricing/api/records/?video_model_id=…&access_route=…`.
6. The selected model/version, route, optional plan, configuration, price record and assigned clip sequences are submitted to `/pricing/api/estimate/`.

The services filter inactive providers, offerings, routes, plans and models; validate provider/offering/route/model/plan relationships; and restrict capability configuration to active, supported entries with current verified evidence. Plans returned by the registry cascade are active and effective for the selected offering and specialty. Model and price APIs do not require a price to exist before returning a model.

### Five Talking Flyer cost panels

`static/js/talking_flyer.js` renders one panel for each `data-operation-estimate` stage. After a clip plan exists, `refreshOperationEstimates()` builds the current full estimate payload and posts it to `/pricing/api/estimate/`. It displays that response's `production_stages` rows. These panels do not independently retrieve provider choices.

Separately, each `[data-tool-stage]` container calls `/pricing/api/catalogue/stages/?calculator_type=talking_flyer&stage_id=…`. That response populates flat tool cards and a descriptive list of model options. Only the video-model group has the provider/offering/route/plan/model selectors. For script and visual model prices the template currently says to add cost assumptions later; the model rows are not item selectors.

## B. Catalogue coverage matrix

**Counting rule:** a “listed tool/model” is an active record returned by `StageCatalogueView` for `calculator_type=talking_flyer` and that exact stage. A “priced” item has at least one effective price row in that response. Providers and offerings are distinct records represented by those rows. A record without a price is still counted as listed and is called out separately. Counts can repeat across stages (Canva, Pexels and Scribe v2 each occur in more than one stage).

| Operation | Listed tools / priced | Listed models / priced | Distinct represented providers | Represented offerings | Current route / active plan coverage | Effective price configurations returned |
|---|---:|---:|---:|---:|---|---:|
| Script & Creative | 1 / 0 | 1 / 1 | 1 | 1 | Claude API route; no active plan | 1 model price; tool price missing |
| Visual Assets | 2 / 2 | 1 / 1 | 3 | 3 | OpenAI API model route; Canva Free plan available to the Canva tool | 2 tool + 1 model |
| Voice & Audio | 6 / 6 | 2 / 2 | 3 | 2 | ElevenAPI and OpenAI API model routes; no active plan | 6 tool + 2 model |
| Video & Clips | 0 / 0 | 12 / 11 | 6 model-maker providers | 3 | Four distinct model-linked route records across Runway Dev and Google API offerings; no active plan | 166 model prices; Gemini Omni Flash has none |
| Editing & Finishing | 5 / 4 | 1 / 1 | 5 | 5 | Scribe v2 has an ElevenAPI route; Canva Free is also available; no route on the other software/tool offerings | 4 tool + 1 model; CapCut tool price missing |

The stage API reported `coverage_status: configured` for all five operations because each has at least one active tool or model. This status does not test price completeness or comparison readiness. All five stage API requests returned HTTP 200 during this audit.

### Database-wide counts at audit time

| Entity | Actual records | Status/effective notes |
|---|---:|---|
| Providers | 14 | All 14 active. |
| Specialties | 6 | All 6 active. |
| Provider offerings | 12 | All 12 active; none inactive. |
| Access routes | 7 | All 7 active; all have `route_type=api`; no subscription or credits route rows. |
| Model/version records | 17 | 16 active, 1 retired (`Google / Gemini Omni Flash Preview`). |
| Production tools | 12 | All 12 active. |
| Model price records | 184 | 170 effective now; 2 inactive, 12 expired, 0 future. All 170 effective rows are officially documented. |
| Tool price records | 10 | All 10 effective now and officially documented. |
| Subscription plans | 5 | 1 active/effective (`Canva Free`, USD 0/month); 4 inactive. |
| Credit packages | 1 | Active Runway Dev package: 1 credit for USD 0.01. |
| Operation prices | 0 | `/pricing/api/operations/` returns an empty result. |
| FX rates | 0 | `/pricing/api/exchange-rates/` returns an empty result. |
| Model capabilities / evidence | 93 / 93 | All capability rows are active/supported; each evidence row is current and officially documented. |

Effective model-price mix: 120 fixed-generation USD rows, 4 formula USD rows, and 46 formula CRD rows. All current model prices are route-bound; none are route-less. The CRD prices depend on the one Runway credit-package record for a fiat interpretation. Tool prices are all USD. Three tool prices are explicit zero-value records (DaVinci Resolve free license, Canva Free allocation, and Pexels asset license); these are recorded zeroes, not missing prices.

## C. Provider and offering inventory

The following is the actual inventory relevant to each operation. It distinguishes stage-mapped choices from additional offerings visible to the broader specialty cascade.

### Script & Creative

- **Stage-mapped:** Anthropic — `Claude API` offering, active API route, one active `Claude Sonnet 4.6` model/version and one effective model price; `Claude API Scriptwriting` production tool has no price row.
- **Broader script specialty cascade:** Anthropic (`Claude`, `Claude API`), Google (`Gemini API`), and OpenAI (`ChatGPT`, `OpenAI API`). The Claude consumer product has an inactive Claude Pro plan and no route. Google/OpenAI offerings are active, but their active model/tool records are not mapped to this stage in `production_stages`.

### Visual Assets

- **Stage-mapped tools:** Canva — `Canva Visual Suite` via `Canva` offering; Pexels — `Pexels Stock Photos & Videos` via `Pexels Photos and Videos`. Each has one effective tool-price row.
- **Stage-mapped model:** OpenAI — `GPT Image 1.5` via `OpenAI API`, one effective route-specific price.
- **Broader image specialty cascade:** Canva (`Canva`), Google (`Gemini API`), OpenAI (`ChatGPT`, `OpenAI API`), Pexels (`Pexels Photos and Videos`), Runway (`Runway Dev`). The active Canva Free plan is the only effective canonical plan returned for these offerings. Google and Runway have API routes but no model mapped to the image stage; ChatGPT/Pexels/Canva consumer offerings have no API route.

### Voice & Audio

- **Stage-mapped tools (all ElevenLabs / `ElevenAPI`):** `Eleven Music`, `Eleven Sound Effects`, `Eleven Voice Changer`, `Eleven Voice Isolator`, `Text to Speech Flash/Turbo`, and `Text to Speech v3`. All six have effective tool prices; the two TTS records bill per 1,000 characters and the other rows are per-unit prices.
- **Stage-mapped models:** ElevenLabs `Scribe v2` through ElevenAPI; OpenAI `GPT Realtime 2.1` through OpenAI API. Each has one effective route-specific price.
- **Broader voice specialty cascade:** ElevenLabs (`ElevenAPI`), Google (`Gemini API`), OpenAI (`OpenAI API`), each with one active API route. Google has no model or tool mapped to the Voice & Audio stage.

### Video & Clips

- **Models (12 total, 11 with current prices):** Alibaba `Wan 3`; ByteDance `Seedance 2.5`, `Seedance 2.5 Flash`; Google `Gemini Omni Flash`, `Gemini Omni Flash 1.2`, `Veo 3.1`, `Veo 3.1 Fast`; Kling `Kling 3 Standard`, `Kling 4 Flash`, `Kling O3 Standard`; MiniMax `Hailuo 3`; xAI `Grok Imagine 1.5`.
- No production tool is mapped to the video stage.
- The listed models are exposed through four distinct model-linked routes: the shared Runway Dev credit API for third-party model makers, Gemini API for Gemini Omni Flash, and two Google Enterprise fixed-quota APIs for the Veo versions. Offering ownership/provider and model maker are distinct for Runway-hosted models.
- The broader video specialty cascade returns Google, Pexels, and Runway as provider choices, with `Gemini API`, `Gemini Enterprise Agent Platform`, `Pexels Photos and Videos`, and `Runway Dev` offerings. Pexels has no active route or model for this stage, so its offering is a dead end in a route/model flow.

### Editing & Finishing

- **Stage-mapped tools:** Blackmagic Design `DaVinci Resolve (Free)`; Canva `Canva Visual Suite`; CapCut `CapCut Video Editor`; ElevenLabs `Eleven Dubbing v1`; Pexels `Pexels Stock Photos & Videos`. CapCut has no price row; the other four do.
- **Stage-mapped model:** ElevenLabs `Scribe v2` via ElevenAPI, with one effective model price.
- The editing specialty cascade itself has three providers and offerings: Blackmagic Design (`DaVinci Resolve`), Canva (`Canva`), CapCut (`CapCut`). ElevenLabs and Pexels are included in the stage catalogue through stage tags even though their offerings are not associated with the editing specialty.

### Plans, routes and incomplete records

All seven current access routes are API routes (Claude, ElevenAPI, Gemini API, two Gemini Enterprise routes, OpenAI API and Runway Dev). There are no actual PAYG or subscription route-type rows; “pay-as-you-go” appears in route names and is generally represented with `route_type=api`. There are no current subscription routes and no current credits route.

The five plan rows are Claude Pro, ChatGPT Plus, Canva Pro, CapCut Pro and Canva Free. The four paid plans are inactive; only Canva Free is currently effective. The effective Canva plan has conditional commercial-use terms and a usage restriction, but no included credit/quantity allowance or add-on price. The four inactive rows should not be presented as current choices.

Two active tools lack any effective production-tool price: Anthropic `Claude API Scriptwriting` and CapCut `CapCut Video Editor`. One active video-stage model lacks any effective model price: Google `Gemini Omni Flash`. These are catalogue gaps, not zero prices. The video selector's model pricing API returns 0 price rows for that model; the model still appears in the active model list.

## D. Cascade relationship audit

| Relationship | Current support | Audit result |
|---|---|---|
| Provider → offering | Provider FK on offering; specialty-scoped retrieval filters active provider/offering and requires the specialty on both sides. | Reliable for existing records. No provider/offering specialty-subset violations found. |
| Offering → route | Route FK to offering; API requires specialty + offering and returns active routes. | Reliable for matching active rows. Product/software offerings without routes remain visible as offerings and may dead-end if treated like API products. |
| Offering → plan | Plan FK to provider and optional offering; retrieval filters active/effective plans for that exact offering/specialty. | Current links are consistent. Four inactive plans are correctly excluded. The one active plan is Canva Free. |
| Route → plan | Optional route plan FK; server validation checks selected route/plan consistency. | No mismatched current links. All current routes are API and have no route plan. A future offering-wide plan list could show a plan incompatible with a route because the plan endpoint is not route-filtered. |
| Provider/offering → model/version | Model has provider FK and many-to-many offerings. Third-party association is restricted to API offerings. | All active models have an offering and route; no current route/model/offering association violations found. Cross-provider API models are a supported case, not a data error. |
| Route → model/version | Route has model M2M; model filtering supports route ID and active states. | Current data links are consistent and the API can filter models through a route. |
| Tool → provider/offering/price | ProductionTool has provider FK, optional offering FK; ProductionToolPricing rows link tool and optional canonical plan. | Useful for products/services, but it is a flat tool path; no AccessRoute/model-version cascade exists for tools. Two active tools have no price. |
| Model/version → price | ModelPricing is version-specific and route-specific; the pricing API filters by model, route, workflow and effective date. | All effective current prices are route-bound. Current model-route lookups are consistent. Price is not a condition for model-list inclusion. |

### Verified cross-provider retrieval bug

The Runway Dev offering and route correctly expose models from Alibaba, ByteDance, Google, Kling, MiniMax and xAI. `/api/video-registry/models/` serializes the **model maker** in each row's `provider` object. In `static/js/talking_flyer.js`, however, `loadModelDetails()` builds the capability URL using the selected **offering provider** dropdown slug. For Alibaba Wan 3 through Runway Dev, the frontend therefore asks for `/models/runway/wan-3/capabilities/`; the API returns 404. `/models/alibaba/wan-3/capabilities/` returns 200. The model list is retrievable, but configuration/capability details for the cross-provider option are not.

### Other cascade/retrieval mismatches

- The generic specialty provider API returns no provider for `music-sound-effects`; its provider count is zero because the Pexels provider has no offering linked to that specialty. The `Eleven Music` and `Eleven Sound Effects` tools are nevertheless returned by the Voice & Audio stage catalogue because they are tagged by stage and attached to an ElevenAPI offering under the voice specialty.
- The video specialty provider list also includes Pexels, whose active Pexels offering has no route and no video-stage model. It is not a selectable model choice after the cascade reaches route/model.
- `createGroup()` permits a production-stage dropdown, but `loadModels()` always sends `stage=video_generation_animation`. Selecting another stage on that group does not change the model filter; the selected stage label and model eligibility can disagree.
- On offering change, active plans are retrieved by specialty/offering, not by selected route. That is harmless for the current API-only routes, but a future subscription route with a route-specific plan would need its plan list filtered or validated against the selected route.

## E. Pricing and comparison readiness

### Available comparison inputs

- Model pricing returns method, rate, unit, currency, model/version/workflow, offering and route, configuration, minimum billable seconds, increment, failed-attempt treatment, formula specification, effective interval, record kind, verification status, and evidence source/check date.
- A structured formula can specify components, units, billing units, minima, increments, rounding, maxima, optionality, per-attempt charging and minimum charge. The existing video UI displays formula quantity inputs and pricing details for configured video-model choices.
- Tool prices provide cost type, method, rate, currency, unit, linked plan ID, included quantity and allocation assumptions, effective interval, verification and evidence.
- Subscription plans store billing period, price/currency, terms, included credits or quantities, add-on credit pricing, and plan evidence. Capability rows carry selectable specifications and verification evidence.
- Current effective model and tool prices are all officially documented. The 93 current capability evidence rows are official/current.

### Gaps that prevent a fair general comparison

- The current data mixes USD per generation, USD formulas, CRD formulas, per 1,000 characters, audio/source minutes, licensed assets, and monthly subscriptions. These cannot be fairly ranked by their displayed rate alone; a comparison needs a normalized production quantity and equivalent capability/route assumptions.
- The 46 effective CRD formula prices need credit conversion. The database has one Runway package at USD 0.01 per credit, but no exchange-rate rows exist. The 4 USD model formulas and 120 fixed-generation USD model prices have different billing bases and selected model configurations.
- There are no FX rates. Available estimate currencies include USD, NGN, EUR, GBP and CNY, but a catalogue price in USD/CRD cannot be reliably converted to the other currencies without an effective FX row. The estimator appropriately exposes missing conversion data rather than treating it as zero.
- No operation-level service prices are configured, so `/pricing/api/operations/` gives the optional service selector no choices.
- The only effective canonical plan is Canva Free at USD 0/month, but it has no numerical included allowance and conditional commercial-use terms. Its zero amount is a real recorded plan price, not a claim that every Canva production is free.
- Claude API Scriptwriting, CapCut Video Editor, and Gemini Omni Flash have no effective price. Their catalogue rows must remain visible with explicit incomplete pricing; they cannot be included in an ordinary priced comparison.
- Model capability/specification coverage is broad for current active models, but the stage response's compact model summary does not include those capabilities. The separate capability endpoint can provide them for models whose provider slug is addressed correctly.
- Model tool-option differences (for example, fixed quota versus API metering, credits, audio mode, model version, and supported settings) require requirement-specific filtering. Price alone cannot establish equivalence.

### API field limitations

- `/api/video-registry/plans/` returns offering ID, period/price/currency, included credits/quantity and verification, but not structured `terms`, add-on credit price/quantity, evidence, or effective dates.
- `/pricing/api/subscription-plans/` returns terms and add-on credits but omits `provider_offering_id`, included quantity/unit, evidence and effective dates. It also serializes a null `included_credits` as the string `"None"`, not JSON `null`.
- `/pricing/api/catalogue/stages/` exposes tool prices and model price summaries including evidence, but the route summaries contain only route ID/name/offering/provider, not route type, pricing method, route-plan link or model IDs. Its `coverage_status` does not account for missing prices.
- Capability details are served separately by `/api/video-registry/models/<provider>/<model>/capabilities/`; the payload includes verification/evidence and selectable constraints. Cross-provider models fail through the current frontend path described above.

## F. API retrieval audit

| Endpoint | Role and observed response |
|---|---|
| `/api/video-registry/specialties/` | Active specialties for the broad selector. |
| `/api/video-registry/specialties/<slug>/providers/` | Providers with an active matching offering; returns zero for music/sound effects. |
| `/api/video-registry/offerings/?specialty=…&provider=…` | Active offerings scoped to an active provider and specialty. |
| `/api/video-registry/access-routes/?specialty=…&offering=…[&model=…]` | Active offering routes, optionally narrowed to model. Returns route type, pricing method, optional route-plan ID and model IDs. |
| `/api/video-registry/plans/?specialty=…&offering=…` | Active/effective canonical plans for the offering/specialty. |
| `/api/video-registry/models/` | Active models filtered by specialty/provider/offering/route/stage/calculator; returns actual model provider, version, workflow, stage and calculator mapping. It does not require effective pricing. |
| `/api/video-registry/models/<provider>/<model>/capabilities/?version=…` | Model/version details and capability/evidence records. Cross-provider model provider slug is currently taken from the wrong selector in the frontend. |
| `/pricing/api/records/?video_model_id=…[&access_route=…]` | Effective model price records with formula/configuration/evidence fields. |
| `/pricing/api/catalogue/stages/?calculator_type=talking_flyer&stage_id=…` | Active stage-mapped tools and models, including records without pricing. All five operation requests returned HTTP 200. |
| `/pricing/api/subscription-plans/` | Active/effective plans, optionally provider-filtered; current response has the omissions and `"None"` issue described above. |
| `/pricing/api/operations/` | Effective operation/service prices; HTTP 200, zero rows. |
| `/pricing/api/exchange-rates/` | Latest effective FX pairs; HTTP 200, zero rows. |
| `/pricing/api/estimate/` | Validates and prices a submitted selection; used by the five cost panels. It is not a catalogue browser. |

The API filters returned HTTP 200 in read-only Django Client requests during this audit. The cross-provider capability detail calls returned 404 using `runway` and 200 using `alibaba` for the same Wan 3 model version. No catalogue mutation was performed.

## G. Stage 1 integration plan

Stage 1 data is in `apps/calculators/models.py`:

- `TalkingFlyerProductionRequirements` belongs to an owner/session and can link to a workspace project and saved estimate; it also retains a JSON breakdown snapshot.
- `FlyerCharacter` links to scenes and an optional voice.
- `FlyerScene` links to multiple characters, visual assets and audio requirements.
- `FlyerVisualAsset` links to scenes and optionally a character; `shared` identifies reuse and `variation_of` separates a scene-specific variation from its shared parent.
- `FlyerVoice` stores narration/dialogue and source/description fields; multiple characters can reference a voice.
- `FlyerAudioRequirement` links audio items to scenes.

These records do not contain catalogue provider, offering, route, plan, model, tool or price selections. There is also no clip-to-scene relation. Estimate history is append-only and already stores `CostEstimate.inputs`/`result` JSON snapshots; Stage 1 requirements are included in that input snapshot and can be reopened.

Recommended Stage 2B integration point: create one selection object per **production item** and carry its requirement record ID in the request and estimate snapshot. A `FlyerVisualAsset` row should have one selection even when its scene M2M contains several scenes. A scene-specific variation is its own asset row and may have a different selection. Voice/audio, script/creative and editing selections should likewise refer to their individual requirement records. Video remains clip-sequence scoped and can optionally carry a scene ID once a stable clip/scene association exists. Existing `CostEstimate` snapshots should contain the resolved per-item selection and pricing snapshots so historical estimates remain reproducible.

Current `ProductionTool` selections are once per tool ID per estimate (duplicate tool IDs are rejected so usage/activities must be combined). Current video components group clips by model and assign `clip_sequences`; neither shape carries Stage 1 asset/voice/audio IDs. These contracts need a deliberate per-item extension, not just another operation-wide dropdown.

## H. Recommended Stage 2B implementation changes

### Essential

1. Fix cross-provider model detail lookup by using the selected model row's `provider.slug` (model maker) for capability requests, while retaining the selected API provider/offering/route for access validation and pricing.
2. Define an operation/item selection contract before adding controls: production requirement ID/type, selected catalogue entity, provider/offering, applicable route/plan, model/tool version, configuration, price record, quantity assumptions, and comparison status. Reject IDs that do not match the owning user's requirement/project.
3. Reuse the existing catalogue and price services. Use the current model cascade for versioned models and a tailored product/tool selector for software or metered tools; do not force a route selector onto non-API products that have no route.
4. Filter each choice by operation/stage and actual capability. Keep unpriced but otherwise relevant rows visible with “price missing”; never treat absence as zero.
5. Expose the route/plan/evidence and allowance fields required for the selected item in the API response. Filter a route-specific plan list by the chosen route where route-plan linkage applies.
6. Add a requirement-aware compare endpoint or service that calculates each eligible alternative for the same user-entered quantity and production constraints. Show different units, included allowances, verification, missing information and capability differences; do not sort on unlike raw rates.
7. Extend `/pricing/api/estimate/` validation and cost summaries to accept multiple independent selections in an operation while preserving the current clip-to-model contract and deduplicating shared asset identities and subscription allocations.
8. Snapshot each per-item choice and resolved catalogue prices in the immutable estimate inputs/results; add regression tests for reopening historical estimates and for missing/inactive/stale catalogue records.

### Optional, data-dependent improvements

- Add a distinct Agent or ToolVersion entity only if real catalogue records require versioned agent configuration that `ProductionTool` cannot express. The current database has no agent entity.
- Add more plan allowances, route types, FX rates, operation prices or providers only when supported by sourced catalogue data; this audit did not create or infer any.
- Improve stage-catalogue completeness metadata to distinguish no record, inactive record, missing route, missing price, unverified price, and fully retrievable/priced options.

### Suggested sequence

1. Add tests reproducing the cross-provider capability failure and the music specialty retrieval gap.
2. Fix model-maker vs access-provider identity in the current video selector and keep its existing regression tests green.
3. Finalize per-item selection and snapshot schemas for each operation, including the shared-asset identity rule.
4. Extend stage catalogue/plan serialization and server validation; test active, inactive, incomplete and foreign-ownership cases.
5. Build comparison logic around normalized requirement quantities and verified capabilities.
6. Add the item-level UI incrementally by operation, then run estimate-history, video-selector, desktop/mobile browser, and Video Generation regression checks.

## I. Risks and regression considerations

- **Video selection:** cross-provider models already appear through Runway Dev, but capability retrieval currently fails when the platform provider is used instead of the model vendor. Fixing that distinction must preserve the API provider/offering/route IDs used by server validation.
- **Cost panels:** all five share the same estimate endpoint and payload. Incomplete pricing or malformed item selections can make all panels show an unavailable/error state; panel-level missing data should not be silently converted to zero.
- **Production requirements:** preserve Stage 1 record IDs and M2M links. One shared asset must remain one selectable asset even when reused in multiple scenes. A variation must remain a separate selectable asset.
- **Saved estimates:** `CostEstimate` is immutable and snapshots inputs/results. New item-selection fields must be additive and old snapshots without those fields must continue to render/reopen.
- **Catalogue records:** current missing price/FX/operation rows make some estimates incomplete. A comparison interface must show that state rather than hide otherwise relevant records or fabricate values.
- **Video Generation calculator:** this audit did not change it. Stage 2B should keep calculator-type filtering explicit and test the Video Generation endpoints and calculator independently because model/tool stage metadata is shared.

## Inspection sources

- `apps/video_registry/models.py`, `apps/video_registry/services.py`, `apps/video_registry/views.py`, `apps/video_registry/urls.py`
- `apps/pricing/models.py`, `apps/pricing/services.py`, `apps/pricing/views.py`, `apps/pricing/production_workflow.py`, `apps/pricing/urls.py`
- `apps/calculators/models.py`, `apps/calculators/services/production_requirements.py`
- `templates/calculators/talking_flyer.html`, `static/js/talking_flyer.js`
- Read-only database queries and GET requests to the catalogue, pricing, plan, FX and estimate APIs.
