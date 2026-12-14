# Task 019-A — Catalogue Architecture Audit

**Project:** Video Calculator  
**Audit date:** 23 November 2026 (Africa/Lagos)  
**Scope:** Read-only audit of the current Django catalogue, pricing, calculator, API, admin, and test architecture before planning Task 019-B.

## Executive summary

The project has a sound normalized foundation for providers, offerings, access routes, model versions, capabilities, pricing evidence, effective dates, subscription/credit records, and immutable estimate snapshots. A model accessed through separate provider offerings/routes can have distinct prices, and the catalogue distinguishes an API route from a consumer subscription route. Missing prices and unknown capabilities are generally explicit rather than treated as zero or as supported.

The pricing formula layer is not yet a general AI-provider catalogue. `ModelPricing` supports fixed-per-generation, per-generated-second, credits-per-generation, and credits-per-second. It scopes prices by workflow, access route, and a scalar configuration object, which handles some combinations such as resolution/audio mode when each exact configuration has a separate price row. It cannot express the market’s broader set of independently billable usage dimensions (tokens, characters, megapixels, input/reference media duration, cache, priority, batch, grounding, and others) or a price made from multiple components. Subscription records cover a base monthly/annual/custom amount, an included credit or unit allowance, and a simple add-on credit package; they do not represent many subscription terms in the brief.

**Recommendation:** keep the existing entity graph and calculator contracts. For Task 019-B, add a versioned, validated structured formula/configuration to pricing records and extend the pure cost engine to evaluate a small, explicit set of composable quantity/rate formulas. Preserve existing method values and snapshots, route scope, evidence, and effective dates. Do not populate researched catalogue rows until the formula and migration/import validation are in place.

No application code, models, migrations, calculator interfaces, or catalogue data were changed for this audit. This document is the only Task 019-A artifact.

## Existing architecture

| Area | Existing records and responsibility |
|---|---|
| Provider and specialty | `video_registry.Specialty` is the shared controlled subject taxonomy. `Provider` identifies a company and links to specialties. |
| Product/access surface | `ProviderOffering` represents a product, API service, software product, or other provider offering. `AccessRoute` represents a specific way to use an offering (subscription, direct API, credits, other), and may link a subscription plan and the models it exposes. |
| Model/version | `VideoModel` represents a provider model version, with provider-scoped slug/version uniqueness, lifecycle dates/status, verification status, and workflow/offering relations. Version is a required part of model identity. |
| Workflow | `Workflow` is a controlled but extensible vocabulary shared by model capabilities and model pricing (for example, text-to-video and image-to-video). |
| Capability/evidence | `Capability` stores model/workflow-scoped status, value, allowed values, ranges, constraints, and input type. Status includes supported, not supported, unknown, and not verified. `Evidence` ties sources/classification/current status to a model or capability. `CapabilityRevision` preserves prior capability state on admin changes. |
| Model pricing | `ModelPricing` stores a model version, optional workflow, optional access route, method, rate, unit, currency, duration minimum/increment, configuration JSON, effective period, failed-attempt billing, and pricing evidence. |
| Other production costs | `ProductionTool` identifies non-model tools/services. `ProductionToolPricing` represents monthly subscriptions, per-unit, per-1,000-unit, or fixed-project charges and simple allocation methods. `ProductionOverheadPricing` represents project overhead. `OperationPricing` represents generic fixed, per-unit, or per-second priced operations. |
| Plans and credits | `SubscriptionPlan` is offering-aware and stores price/currency/period, included credits or one included unit quantity, add-on credit pack, and basic allocation assumptions. `CreditPackage` stores priced credit bundles. Model credit usage is denominated as `CRD` and can be valued using a plan balance/add-on or credit packages. |
| Currency | `ExchangeRate` stores immutable, effective-dated fiat conversion rates with source/verification metadata. The engine converts at the estimate's as-of date and reports missing/stale conversion data as incomplete. Credit units are explicitly excluded from FX records. |
| Estimates | `CostEstimate` stores JSON input and result snapshots and is append-only through the customer save path. Snapshots retain resolved pricing/evidence and calculator type; detail/reuse reads the saved input snapshot rather than recalculating it in place. |

## Pricing calculation and catalogue workflow

1. Calculator POSTs a versioned contract to the pricing estimate endpoint. The request cannot supply authoritative price fields.
2. `prepare_estimate_inputs()` validates calculator contracts and selections; resolves provider/model/workflow/route/tool/plan/pricing rows server-side; chooses records effective at the requested as-of time; and serializes price, currency, configuration, failed-attempt policy, and evidence into an input snapshot.
3. The deterministic `ProductionCostEngine` consumes the normalized, database-free input. It computes billable units, retries, credit package/plan valuation, FX, subscriptions/tools, overhead, cost and commercial totals. Missing required valuation information makes the estimate incomplete rather than silently assigning a price.
4. The estimate service optionally appends the resolved input/result to `CostEstimate`; saved snapshots are returned by estimate detail and used as the starting input for reuse.
5. Read-only JSON endpoints expose registry selection data, model-price records, exchange rates, operations, plans, and estimate calculation/detail. Django admin is the current human catalogue editor.
6. `populate_researched_catalogue` is a first-party research import command. It defaults to a transactionally rolled-back dry run and requires `--apply` to commit; helper lookups use `get_or_create`, preserving rows that already exist. `seed_initial_data` checks migrations/schema before invoking it. This is useful for reviewed bootstrap data, but it is not yet a general audited import/update/reconciliation workflow.

API access routes and consumer-product subscription offerings are distinct catalogue entities. Prices are tied to an access route where supplied, and route-specific selection is validated against the model/offering association. A subscription plan is separately represented and may be associated with an offering and route. Pricing evidence records source URL, description, checked time, and verification class; effective-dated records are selected using half-open periods. Existing price identity/rate fields are protected from ordinary edits by model validation/admin controls, with a new effective record expected for a changed price.

## Pricing-method coverage

“Partial” means a basic case can be represented, but one or more material pricing dimensions or rules in the request cannot.

| Market pricing method/dimension | Current support | Audit finding |
|---|---|---|
| Video fixed per generation/request | Supported | `fixed_generation`; retry and failed-attempt policy are modeled. |
| Video generated-second pricing | Supported, partial | Per second with minimum billable seconds and billing increment. No first-class per-minute unit; linear conversion can be manually normalized, but it loses the provider’s quoted unit/formula. |
| Video token pricing | Missing | No input/output token quantity dimensions for `ModelPricing`. |
| Video credits/subscription credits | Partial | Credits per generation/second, package pricing, included credits, remaining balance, add-on packages, and marginal/economic allocation exist. Credit consumption by distinct operation/model/configuration is not catalogued as a general rule. |
| Resolution/audio-dependent pricing | Partial | `configuration` JSON can scope separate price records, but no schema validates allowed price dimensions, coverage completeness, precedence, or fallbacks. Every combination requires rows. |
| Input video/reference video duration | Missing | Only generated output duration is a first-class billable quantity. |
| Reference image charge; image-to-video/video-to-video/text-to-video | Partial | Workflow/capability records identify capability/workflow. There is no independent reference asset count/megapixel/token price component. |
| Minimum generation charge/duration and billing increments | Partial | Minimum/increment are specifically seconds-based; no generic minimum amount, request quantity increment, or other unit minimum. |
| Preview/draft/enhancement, fixed + variable, standard/priority, batch | Missing/partial | Configuration can separate rates, but formula components, processing tier, batch discount/surcharge, and multi-part charge are not first-class. |
| Promotion pricing | Partial | Effective-dated prices can represent a temporary rate, but promotions are not a separate object with standard-price linkage, eligibility, code, regional/customer constraints, or explicit precedence. A promotion should not overwrite the standard record. |
| Failed-generation charge/refund | Partial | Failed-attempt billing supports billable/free/unknown. Refund semantics, partial refunds, and provider-specific retry distinctions are absent. |
| Images: per image / per megapixel / resolution / quality / batch | Partial/missing | Fixed generation can stand for a per-image price; image specialty/workflow/capability and configuration can describe modes, but megapixels, resolution-tier formula, quality, and batch are not validated formula dimensions. |
| Image token input/output, references, edit/inpaint/outpaint/upscale | Missing/partial | No generic token or input-asset quantities; workflows/capabilities can identify features but not price them independently. |
| Audio: character/token/minute/hour/request/generation | Partial | Tool prices support per-unit and per-1,000 units with a unit label; operations/model support fixed/per-unit/per-second. There is no normalized audio quantity vocabulary or per-hour/audio-minute model formula. |
| Voice cloning, TTS, STT, dubbing, lip sync, SFX, music, isolation, changer | Partial | Specialties/workflows/tools can catalogue activity; per-unit tool pricing can cover simple usage. Multiple simultaneous billable units and feature-specific model rates are not represented generically. |
| Native audio in video generation | Partial | Model capability and configuration-specific rates can mark/model audio modes; pricing depends on manually materialized combinations. |
| LLM input/output/cached/reasoning/image/audio/video tokens | Missing | No token categories, token counters, cached input rate, storage rate, or separate modality rates in model pricing. |
| Standard/batch/flex/priority processing | Partial | A scalar configuration can distinguish a mode if separate records exist; no controlled processing-tier dimension or fallback policy. |
| Search/grounding/tool charges/free tier | Partial/missing | `OperationPricing` or a production tool can model a separately selected fixed/per-unit price. It is not composable automatically with a model request or its free allowance. |
| Monthly/annual/custom subscription price | Supported, partial | Period and price exist; annual price can be stored as an annual plan record. No monthly/annual same-plan relationship, region/tax/seat variants, promotion or normalized billing cadence calculation. |
| Included credits/usage and overage | Partial | One included credit quantity and one included unit/allowance; model credit add-ons and packages supported. No per-operation consumption schedule, multiple allowances, rollover/expiry, tiered overage, or threshold rules. |
| Commercial-use rights, seats, concurrency | Missing | Not modeled as structured plan terms/constraints. |
| Subscription allocation | Partial | Monthly projects, monthly hours, or manual allocation. No usage-share, seats, concurrency, credit-consumption, or configurable allocation formula. |

## Findings against the audit questions

1. **Provider/model structure:** normalized `Provider` and provider-owned `VideoModel`; model has lifecycle/status, specialties indirectly through provider/offering, workflows, and documentation links.
2. **Model version:** represented directly by `VideoModel.version`; `(provider, slug, version)` is unique. No separate model-family/version parent entity, but current version identity is explicit and sufficient for distinct rows.
3. **Access route/offering:** `ProviderOffering` distinguishes products/API/software; `AccessRoute` separately distinguishes subscription/API/credits/other and associates a route with models. This supports different access routes for the same underlying named model, provided each route is actually registered.
4. **Specialty/workflow:** specialty is a reusable taxonomy; workflow is a controlled vocabulary connected to model capabilities and price rows. The workflow model can be shared across calculators.
5. **Pricing model/service:** `ModelPricing`, tool/overhead pricing, operation pricing, plans, credit packages, and exchange rates are separate. `services.py` resolves active records and snapshots them before calling the pure engine. Model pricing formulas remain narrow.
6. **Capability/evidence:** capability state/value/range/configuration and model-linked evidence exist; changes to a capability preserve prior state in `CapabilityRevision`. Pricing evidence is embedded in price rows rather than a separately versioned evidence entity.
7. **Subscription/credits:** plans, credit packages, plan balances, add-on credit pricing, and marginal-vs-allocated credit valuation exist. Broader subscription entitlements/terms do not.
8. **History/effective dates:** pricing records have effective start/end, active flag, and evidence; model prices reject overlapping active scopes and protect identity/rate edits. Exchange rates and capability revisions have their own history. Some model-level lifecycle metadata is editable and not an append-only revision log.
9. **Currency/FX:** ISO-like 3-letter fiat code validation and effective-dated directed exchange rates are present. Engine conversion is explicit; CRD is reserved for credits. No automatic market data feed is part of this pre-production estimator.
10. **Snapshots/immutability:** `CostEstimate` stores JSON input/result snapshots and customer saving is append-oriented. The engine snapshots resolved pricing/evidence. DB-level universal immutability triggers are not evident; model/service/admin controls provide the application contract. Legacy/general estimate rows can have null ownership.
11. **Admin:** provider, offering, route, model, workflow, capability/evidence/revision, pricing, plans, packages, FX, and estimate admin registrations exist. Several admins make pricing identity fields read-only on change and disable edits to estimate/revision records. Admin validation calls `full_clean()` in key registry/pricing paths. This is suitable for manual curation, but high-dimensional formulas will need JSON/formula validation and a clearer preview/coverage interface.
12. **API endpoints:** read-only registry and selection APIs exist; pricing APIs list effective model prices, operations, exchange rates, and plans; estimate POST resolves prices server-side and can persist a snapshot. There is no catalogue write/import API, generalized formula schema API, or dedicated promotion/plan-entitlement API.
13. **Calculator integration:** Talking Flyer and Video Generation share the production cost engine and price resolution service, with calculator-specific versioned contracts. Video Generation selects an AI model per AI-generated scene. This is an estimate planner only; no generation execution/API calls are present.
14. **Formula capabilities:** fixed generation, second, credit generation/second; fixed/per-unit/per-1,000/fixed-project tool pricing; fixed/per-unit/per-second operation pricing; project overhead; and subscription allocation. Engine branching is Python-coded and is not yet a data-driven formula evaluator.
15. **Tests/fixtures:** pricing API/model, pure cost engine, contracts, migrations/schema repair, initial catalogue import, registry behavior, workflow costing, customer Talking Flyer, and customer Video Generation tests exist. Coverage includes FX missing/stale, credits/add-ons/subscription allocation, retries, price lookup, and snapshot/customer flows. Current tests do not constitute market-wide formula coverage for the dimensions in this audit.

## Minimal Task 019-B plan

### 1. Extend price rows with a versioned structured formula

Add one nullable JSON field to `ModelPricing` (and only extend other pricing families where real catalogue use cases require it), for example:

```json
{
  "schema_version": 1,
  "components": [
    {"key": "output_video", "quantity": "generated_seconds", "rate": "0.10", "unit": "second"},
    {"key": "input_video", "quantity": "input_video_seconds", "rate": "0.02", "unit": "second"}
  ],
  "dimensions": ["resolution", "audio_mode", "processing_tier"],
  "minimum_charge": null,
  "billing_increment": null
}
```

This is an illustrative contract, not a prescribed final schema. Prefer rates scoped as immutable effective-dated price records and formula components that name a supported quantity/dimension over arbitrary executable expressions. Do not use `eval`, provider-specific Python branches, or client-supplied prices. Keep legacy `method/rate/unit` rows readable; either adapt them to an internal normalized formula or have a deterministic legacy path. The extension should represent a sum of independently billable components and, only where justified, explicit tier/discount rules. Define rounding, missing-quantity, minimum, increment, and unsupported-dimension behavior in the contract.

### 2. Keep concerns separate

- Keep API and consumer subscription pricing as separate offerings/routes/plans.
- Continue associating every model price with an optional/required access route according to policy; never merge equivalent-looking prices across platforms.
- Add a distinct promotion record or a clearly linked promotional price variant with effective dates, source/evidence, eligibility/scope, and explicit standard-price relation. Do not mutate the normal rate to apply a promotion.
- Extend `SubscriptionPlan` through structured terms only after defining units and semantics for rollover, expiry, seats, concurrency, commercial use, regional pricing, tax, overage, and per-operation credits. Do not overload the current single included-quantity field with incompatible semantics.

### 3. Validate on both boundaries

Build one pure validator/normalizer for formula JSON and use it in model `clean()`/save, import preflight, and service serialization. Validate schema version, allowed component keys and units, decimal-safe positive rates, nonnegative minimums, dimension selectors, unique component identifiers, currency/CRD rules, scope/route consistency, and effective interval overlap. Resolve required quantities from normalized calculator inputs; reject conflicting/unknown dimension combinations or return explicit incomplete cost. Unknown capability remains unknown. An absent formula/price must remain unpriced, never zero.

### 4. Data import and review

Use a versioned, machine-readable source file (or equivalent reviewed dataset) containing stable natural keys, provider/offering/route/model version/workflow, capability facts, formula/configuration, currency, effective dates, source URL/title, checked date, verification class, and notes. Add a preflight command that is dry-run by default and reports create/update/no-op/conflict counts plus duplicate and missing-reference errors. Explicitly distinguish an intentional new effective-dated price from a correction to an existing row. Require an explicit apply flag after review; use a transaction and idempotent stable keys; preserve existing snapshots. Do not rely on silent `get_or_create` no-op behavior when the incoming definition conflicts with an existing row.

### 5. Compatibility and rollout

Keep calculator request schemas and public calculator interfaces unchanged for the first formula migration. Add the formula field as nullable; preserve all existing method fields and legacy snapshot readers. New calculations may emit richer line-item snapshots while historical estimate detail continues returning its stored result unchanged. Test both SQLite and PostgreSQL-compatible schema/constraints; avoid vendor-specific JSON SQL where not needed. No additional dependency should be necessary.

## Validation strategy for Task 019-B

- Pure formula tests for every accepted quantity, sum-of-components, minimum, increments, exact configuration selection, batch/priority variants, rounding, missing quantity, zero/unknown price, and unsupported schema.
- Model/service tests for route-specific pricing, disjoint effective periods, promotion coexistence, evidence/verification propagation, and admin/import validation.
- Import tests for dry run rollback, repeatability, duplicate natural keys, conflict detection, and no data changes without `--apply`.
- Regression tests for existing fixed-generation/per-second/credits pricing and Talking Flyer + Video Generation contract/snapshot/reuse behavior.
- Migration checks on SQLite and PostgreSQL (including JSON field/constraints and existing rows); historical snapshots should compare byte-for-byte or semantically unchanged.
- Full Django suite after focused tests. Browser checks are only needed if catalogue/admin/customer UI surfaces change; the recommended initial formula work can remain behind the existing interfaces.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| A generic formula becomes an unsafe mini-language | Use allow-listed quantity keys and arithmetic operations only; no executable expressions or arbitrary client formulas. |
| Existing `method/rate` users or snapshots break | Nullable additive field, versioned normalization, legacy path, and regression fixtures for every existing method. |
| Price combinations are incomplete or silently select the wrong row | Require exact dimension matching or an explicitly declared generic fallback; detect ambiguous/missing combinations during validation/import. |
| Promotion overwrites standard pricing | Separate linked promotion records and test overlapping standard/promotion validity. |
| Unverified data appears definitive | Carry verification status and source through every line/snapshot; report unverified distinctly from officially documented. |
| Provider terms change while estimates are saved | Preserve resolved formula, scope, evidence, and `as_of` values in the immutable estimate snapshot. |
| JSON behavior differs across databases | Keep validation in portable Python and use conventional JSON fields; test migrations and reads against both supported databases. |
| Shared pricing changes regress either calculator | Preserve contract versions and run shared engine plus both customer-facing regression suites. |

## Test execution

The audit did not modify application behavior. The full Django test suite was run against the current working tree:

```text
.venv\Scripts\python.exe manage.py test --verbosity 1
Ran 200 tests in 115.036s
OK
System check identified no issues (0 silenced).
```

This result reflects the existing working tree, including the preceding Tasks 015–018 changes. It does not validate the proposed future formula extension or constitute a production-database migration rehearsal.
