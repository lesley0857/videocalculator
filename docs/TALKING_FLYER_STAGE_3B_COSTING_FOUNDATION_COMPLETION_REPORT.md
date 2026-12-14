# Talking Flyer Stage 3B: Costing Foundation Completion Report

**Completed:** 27 November 2026 (Africa/Lagos)  
**Scope:** Typed item-level pricing resolution and prepared-snapshot integration for Talking Flyer.

## 1. Implemented contract

Added `apps/pricing/item_costing.py` with typed `QuantityAssumptions` and `ResolvedFlyerItem` contracts and `resolve_talking_flyer_item_costs(...)`. It resolves one identity per persisted visual asset, voice requirement, or audio requirement. Each normalized item carries its requirements-record ID, item type and UUID, operation/stage, scene/character/variation links, selected and resolved catalogue identities, pricing evidence, quantity and unit assumptions, attempt assumptions, allowance information, status, and any incomplete reason.

Script/creative work has no individual persisted requirement row: the existing `script_review_required` boolean is not an item identity. Editing work likewise has no persisted editing requirement record. No new identities were invented. Planned video clips remain in the established clip-planning and model-component contract; this resolver does not rewrite clip assignments or component structures.

## 2. Resolver and estimate integration

`prepare_estimate_inputs(...)` accepts a validated requirements record and adds `production_item_costs` only for Talking Flyer. The save-prepare request obtains that record through the existing session and authenticated-owner-scoped lookup, persists the submitted breakdown/selections, then includes the resolver output in `resolved_snapshot`. The existing `ProductionCostEngine` remains the calculation engine; item lines are resolution evidence for later stages and do not add costs in Stage 3B.

The requirements API now accepts optional per-item pricing-record and assumption data while continuing to normalize catalogue labels from database records. No model fields or migrations were added.

## 3. Price resolution and validation

- Models resolve through the existing effective-dated `ModelPricing` lookup, preserving method, rate, unit, currency, failed-attempt policy, evidence, verification, and effective dates.
- Production tools resolve through effective `ProductionToolPricing` records, preserving usage/subscription method, unit, currency, evidence, verification, and effective dates. A specified record must be effective for the estimate date. When multiple active records apply without an explicit record selection, the result is incomplete and preserves the available pricing options.
- `OperationPricing` is not attached to the current asset, voice, or audio selection contract. It remains in the existing operation pipeline and is not forced onto these item types.
- Missing prices remain explicitly incomplete. A verified zero tool price remains a selected pricing record with rate zero, distinct from a missing price.
- Catalogue resolution checks item ownership, item membership, active provider/offering/route/plan/model/tool status, calculator and production-stage eligibility, operation activity and specialty, provider/offering/model relationships, route and plan compatibility, and price-record applicability.
- Client-provided price, currency, or FX values are not accepted as authoritative. Decimal quantities are normalized safely. Client-originated quantity, attempt, and allowance assumptions are labeled `user_estimate`; client values cannot self-label as provider-reported actuals or server-derived values.
- Attempt counts are checked for valid integer values and contradictions. Tool pricing is explicitly marked as lacking model-style attempt accounting. Unknown model failed-attempt policy remains incomplete when relevant.
- Allowance units must match the selected price unit (or a structured formula component unit); remaining allowance cannot exceed its stated included amount. Missing numeric plan allowance is represented as unknown and never treated as unlimited.

## 4. Asset identity and historical integrity

A shared asset produces one item with its full scene list. A separately persisted variation produces its own item and retains `variation_of`, character, and scene relationships. Item resolution is included in newly prepared saved-estimate snapshots. Existing `CostEstimate` records are immutable and were not modified or recalculated.

## 5. Verification

- Focused resolver and snapshot integration tests: **6 passed**.
- Full Django suite: **236 tests passed** in 153.035 seconds.
- `manage.py check`: **no issues**.
- `manage.py makemigrations --check --dry-run`: **no changes detected**.
- JavaScript syntax check for `static/js/talking_flyer.js`: **passed**.
- Python compilation of changed Python modules: **passed**.
- `git diff --check`: **passed**; Git emitted existing LF-to-CRLF working-copy notices.
- Tests used Django's isolated test database. No browser acceptance was performed.

## 6. Limitations and scope

This establishes identity and authoritative pricing resolution only. It does not compute script tokens, image generations or retries, audio usage, editing costs, subscription allocation, FX conversion, or per-item operation totals. Formula-priced models retain their formula evidence, while operation-specific formula quantities remain incomplete for a later stage. Existing tools can have multiple valid pricing records; an explicit record selection is required to disambiguate them.

Video Generation customer workflow code was not changed for this stage; the new resolver is only called when a Talking Flyer requirements record is explicitly supplied. No Stage 3C work was started.

## 7. Workspace preservation

The workspace contained substantial uncommitted work before Stage 3B, including earlier Talking Flyer stages, pricing, Video Generation, catalogue, and documentation changes. Those existing changes were preserved; this task edited only the pricing resolver/integration, Talking Flyer selection validation/tests, and this report. No catalogue rows, price rows, migrations, or saved estimates were changed.
