# Task 020 — Catalogue Population and Stage Integration Report

**Date:** 23 November 2026  
**Status:** Implemented and tested; catalogue coverage is useful and stage-backed, with research and browser-acceptance gaps documented below.

## 1. Executive summary

Task 020 fixed the root integration problem behind “No matching catalogue tools are configured.” The Talking Flyer UI used a single-stage activity heuristic and the currently selected video-model specialty to filter tool options. That could hide a valid voice or editing tool even when its database record existed. The project now has a stage-specific API backed by the existing provider, offering, model, tool, price, workflow, and stage-mapping records. Both calculators retrieve their stage data through that API.

The local production catalogue now has 14 providers, 16 active model records, 12 production tools, 10 production-tool price records, and 184 model-pricing records. The active stage API returns 12 video models, including records with incomplete pricing. The importer is repeatable: a second dry run reported `created=0; updated=0`.

The project has broad baseline coverage, not an exhaustive census of every commercial provider and product named in the task. Some commercially relevant categories and direct provider routes remain to be researched. No browser automation is available in this environment, so frontend verification is based on API-backed UI wiring, template inspection, JavaScript syntax checks, and Django customer-workflow tests; it is not a claim of live browser acceptance.

## 2. Architecture inspected

The implementation keeps the existing catalogue as the source of truth:

- `Provider` and `ProviderOffering` identify origin companies and products/API offerings.
- `VideoModel` and `Workflow` represent versioned models and supported work types.
- `Capability` and `Evidence` record capability and source evidence.
- `AccessRoute` separates direct APIs, subscription routes, and aggregator routes.
- `ModelPricing`, `ProductionToolPricing`, `SubscriptionPlan`, and `CreditPackage` retain price scope, effective dates, source, currency, and pricing details.
- `ProductionTool` represents non-model production services and tools.
- `production_stages` and `calculator_types` on models and tools provide shared stage and calculator mappings.

No parallel frontend-only catalogue was introduced. The new endpoint is `GET /pricing/api/catalogue/stages/?calculator_type=…&stage_id=…`. The model-list API also accepts `stage` and `calculator_type` filters.

## 3. Production stages and catalogue applicability

| Calculator stages | Catalogue role |
|---|---|
| Talking Flyer: Script & Creative | Script-writing model/service choices; manual cost supported when a chosen tool lacks a representable price. |
| Talking Flyer: Image & Visual Assets | Image models, visual tools, and stock assets. |
| Talking Flyer: Voice & Audio | Speech, audio generation, music, sound effects, voice conversion/isolation, and transcription. |
| Talking Flyer: Video Generation & Clip Planning | Video models and per-scene generation choices. |
| Talking Flyer: Editing & Finishing | Editors, dubbing, stock, transcription/caption-related support, and finishing tools. |
| Both: Project Cost Assumptions | Intentionally not a catalogue-selection stage; it accepts user-entered cost assumptions. |
| Both: Final Cost & Pricing Summary | Summary only; no catalogue query is appropriate. |
| Video Generation: Project Brief and Scene Planning | Configuration/planning stages. Scene-level model choice is handled in the generation workflow, not by treating planning itself as a tool catalogue. |

The API returns `coverage_status=not_applicable` for project-cost assumptions and does not misrepresent configuration or summary stages as empty catalogue failures.

## 4. Categories, providers, models, tools, and prices added

The reviewed import includes:

- **Script:** Claude API Scriptwriting as an unpriced, token-volume-dependent manual-cost option; Claude Sonnet 4.6 model pricing is represented separately in the model catalogue.
- **Image and stock:** GPT Image 1.5, Canva Visual Suite, Pexels stock photos/videos, with a separate free Canva plan record.
- **Voice/audio:** ElevenLabs TTS v3 and Flash/Turbo, music, sound effects, voice changer, voice isolator, dubbing, and Scribe transcription pricing; OpenAI Realtime is also present as a model record.
- **Video:** Google Veo 3.1 and Veo 3.1 Fast on Google Cloud routes; Seedance 2.5 plus Seedance 2.5 Flash, Kling 3 Standard, Kling O3 Standard, Kling 4 Flash, Wan 3, Hailuo 3, Gemini Omni Flash 1.2, and Grok Imagine 1.5 through **Runway Dev**.
- **Editing and finishing:** Canva, CapCut, DaVinci Resolve Free, Pexels stock assets, ElevenLabs dubbing, and Scribe transcription/editing support.

Runway Dev models retain the origin provider and a separate Runway API offering/access route. The listed credit prices are not presented as direct prices from Kling, ByteDance, Alibaba, MiniMax, Google, or xAI. Configuration-specific prices are kept separate. For the new Runway video rows, output-second prices are available while extra reference-input charges, account eligibility, or other endpoint-specific parameters are called out where not included in the simplified estimate.

Examples of pricing treatment:

- Veo prices use the Google Cloud fixed-quota API route and separate audio/video-only configurations.
- Runway Dev Seedance 2.5 retains output and reference-video formula components, caps, and minimum charge.
- ElevenLabs tool rates use the documented units and API route.
- Canva Free, DaVinci Resolve Free, and Pexels are represented as zero-cost/licensed options with their applicable limitations, not as invented paid-plan estimates.
- CapCut and Claude script assistance remain visible when an exact applicable price cannot be represented; the user can enter a manual cost.
- Gemini Omni Flash 1.1 remains visible with a missing/incomplete-price status because its additional input-token charges cannot be fully captured by the current video-second calculator.

## 5. Evidence sources and verification

The importer records first-party evidence URLs and checked dates. Primary sources used include:

- [Runway API pricing](https://docs.dev.runwayml.com/guides/pricing/) and [Runway API model list](https://docs.dev.runwayml.com/guides/models/) for aggregator routes, model IDs, and credit rates.
- [Google Cloud Veo 3.1 model documentation](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/veo/3-1-generate?hl=en) and [Google Cloud generative AI pricing](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing) for Cloud Veo route and pricing.
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Gemini API model docs](https://ai.google.dev/gemini-api/docs/models/gemini-omni-flash) for Gemini API status and cost limitations.
- [ElevenLabs API pricing](https://elevenlabs.io/pricing/api) for voice/audio usage rates.
- [Canva pricing](https://www.canva.com/pricing/) for plan information.
- [Pexels license](https://www.pexels.com/license/) for asset-use restrictions.
- [DaVinci Resolve product page](https://www.blackmagicdesign.com/products/davinciresolve) for the free and Studio product distinction.
- [OpenAI API pricing](https://platform.openai.com/pricing/) and model documentation are recorded for OpenAI API entries.
- [Anthropic API pricing](https://platform.claude.com/docs/en/about-claude/pricing) and [Claude Sonnet 4.6 docs](https://platform.claude.com/docs/en/models/sonnet-4-6/overview) are recorded for Claude.

API `pricing_status` is independent of catalogue inclusion. The current video stage has 2 verified-priced rows, 9 partially verified rows, and 1 row with missing pricing. Video rows marked partial should be checked against the current model-specific endpoint and account availability before treating them as production commitments. Tool pricing may also be region- or plan-dependent.

## 6. Stage mapping and filtering corrections

`VideoModel` and `ProductionTool` now carry validated production-stage and calculator-type mappings. The importer assigns the active models/tools to their relevant stages. The new video additions all map to `video_generation_animation`.

The Talking Flyer stage loader no longer infers a single stage from a tool’s first activity and no longer hides a voice tool because the user selected a video specialty. It requests the requested calculator/stage from the stage catalogue API. It distinguishes a failed API request, a stage with no applicable records, and records that exist without a complete price.

The Video Generation page requests and displays stage catalogue panels from the same endpoint. Its model list requests the selected stage and calculator type. Existing per-scene model assignment remains in the generation workflow.

## 7. Database and API retrieval results

The local database currently reports **14 providers, 16 active models, 12 production tools, 10 production-tool pricing records, and 184 model-pricing records**. One model is retired and its history remains preserved. There are two inactive model-price rows; records are not deleted merely because they are not usable for a current complete estimate.

Each API result below was queried through Django’s test client against the local database. The same counts apply to both calculator types because the records are currently mapped to both.

| Calculator | Stage | DB mapped records (tools + models) | API tools | API models | Pricing status notes | Customer UI retrieval path |
|---|---|---:|---:|---:|---|---|
| Talking Flyer | Script & Creative | 2 | 1 | 1 | Claude API tool has missing price; model is priced. | Stage API loader |
| Talking Flyer | Image & Visual Assets | 3 | 2 | 1 | Current returned records have prices/licensed zero-cost records. | Stage API loader |
| Talking Flyer | Voice & Audio | 8 | 6 | 2 | Two model rows partially verified; tool prices returned. | Stage API loader |
| Talking Flyer | Video Generation & Clip Planning | 12 | 0 | 12 | 2 verified, 9 partial, 1 missing-price model. | Stage API loader plus model selector |
| Talking Flyer | Editing & Finishing | 6 | 5 | 1 | Four tools priced; CapCut missing/incomplete; Scribe partial. | Stage API loader |
| Video Generation | Script | 2 | 1 | 1 | Same price handling as Talking Flyer. | Stage catalogue panel and API-backed script/model flow |
| Video Generation | Image & Visual Assets | 3 | 2 | 1 | Same image catalogue as Talking Flyer. | Stage catalogue panel |
| Video Generation | Audio | 8 | 6 | 2 | Same audio catalogue as Talking Flyer. | Stage catalogue panel and calculator controls |
| Video Generation | Video Generation | 12 | 0 | 12 | Per-scene model flow plus listed stage catalogue. | Stage catalogue panel and per-scene selector |
| Video Generation | Editing & Finishing | 6 | 5 | 1 | Same editing catalogue as Talking Flyer. | Stage catalogue panel |
| Both | Project Cost Assumptions | 0 | 0 | 0 | `not_applicable`; user-entered assumptions are expected here. | Manual cost-entry UI |

The API returned HTTP 200 for all queried stage/calculator combinations. The UI retrieval paths are wired to display the API response; this table does not claim a live-browser session.

## 8. Manual entry and saved estimate behavior

Manual stage expenses now preserve provider, product/model, service description, access route, total amount and currency, quantity, billing unit, pricing assumption, notes, and user-estimated cost status. These details travel with the production workflow input and are included in the stage/project calculation and saved estimate input snapshot.

Quantity and billing unit describe the user’s assumption; the entered amount is the total project cost and is not silently multiplied again. Unpriced AI script selection requires an explicit matching manual script-stage estimate; missing prices do not become zero. The estimate output marks the script tool line as a manual estimate.

## 9. Corrections and implementation files

- Added stage and calculator mappings to the existing model/tool schema and migrations.
- Added stage filtering to the model API and a new stage catalogue endpoint.
- Updated the idempotent researched catalogue importer with providers, tools, prices, routes, stage mappings, and the priority Runway video rows.
- Updated Talking Flyer and Video Generation frontend retrieval/rendering.
- Extended manual cost assumptions and added validation for quantity and unpriced script tools.
- Added regression coverage for stage API filtering, calculator isolation, missing-price display data, importer idempotency, manual assumptions, and unpriced AI script cost handling.

## 10. Test and check results

- Focused catalogue/workflow/customer tests: **34 passed**.
- Full Django suite: **226 passed**, 0 failures, 0 errors.
- `manage.py check`: no issues.
- `makemigrations --check --dry-run`: no changes detected.
- `node --check` passed for `production_cost.js`, `talking_flyer.js`, and `production_workflow.js`.
- Import apply succeeded; repeat dry run returned `created=0; updated=0; failed=0`.
- Stage API query returned HTTP 200 for all tested stage/calculator combinations.

## 11. Browser acceptance

Browser automation is not available in this execution environment. No screenshots or live desktop/mobile interaction were performed. The frontend uses API-backed loading paths, JavaScript syntax passes, and Django tests verify calculator/customer endpoint behavior, but those checks are not a substitute for browser acceptance of selection, responsive layout, save/reload, and navigation.

## 12. Remaining gaps

Task 020 established functional stage coverage but the catalogue is not exhaustive. Follow-up research and verification are still needed for:

- Direct API/provider routes and full input/output billing formulas for additional script and image models, including current OpenAI/Google/Black Forest Labs, Midjourney, Adobe Firefly, Ideogram, Recraft, and Leonardo offerings.
- Additional direct video routes such as Luma, Pika, current OpenAI video availability, and origin-provider routes for models currently listed through Runway Dev.
- Full endpoint-specific capabilities and all input surcharges for the newly added Runway models; their API prices are route-scoped output estimates and several are marked partial.
- Broader Adobe Premiere/Firefly, Descript, and other editing/subtitle/caption/stock/music catalogues and their regional subscription/asset-purchase terms.
- Browser acceptance in desktop and mobile layouts, including selecting each stage tool, configuring price options, saving and reloading estimates.
- Verify there are no stage-specific compatibility gaps in all possible saved project variants; current API coverage is calculator-wide and the same records are exposed to both calculator types.

The current system correctly exposes existing records and missing-price statuses, but the gaps above mean no claim is made that every named commercial product or access route has been populated or live-tested.

## 13. Recommended next task

Run **Task 021 — Direct Provider Coverage and Browser Acceptance**: research and populate the remaining high-priority direct routes using first-party sources; complete model-specific capability and input-pricing evidence for the Runway routes; then perform desktop/mobile browser acceptance for both calculators and confirm select/configure/save/reload behavior.
