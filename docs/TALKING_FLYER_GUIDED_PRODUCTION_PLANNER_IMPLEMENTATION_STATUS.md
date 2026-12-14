# Talking Flyer Guided Production Planner — Implementation Status

**Updated:** 30 November 2026 (Africa/Lagos)  
**Status:** In progress; audit, first catalogue-comparison slice, the script-input failure fix, and one additional researched scriptwriting provider are complete. This is not a claim that the entire multi-stage project is finished.

## Revised scriptwriting workflow slice (1 December 2026)

- Renamed the first operation to **Scriptwriting and Creative Development** and changed the customer prompt to request the equivalent script to develop.
- Removed the preparation-method, project title, script title, idea, original prompt, and additional context inputs from the customer page and payload.
- Renamed the revision count to future requested revisions. Script token estimates now use the supplied script itself as input context, with the same configured token-per-word assumption for input and output; revisions scale from that script length.
- Hid the reconstructed historical-creation display from the operation estimate. Script development and requested-revision lines remain part of the selected catalogue model estimate.
- No schema migration was needed. Legacy contract fields and the legacy `script_cost_estimates` response builder remain internally for compatibility at this point; they are not proof that the revised workflow is complete.
- Provider-by-provider comparison against the same user script, subscription plan comparison/allocation for writing, requirement-specific inputs, and removal of the legacy historical response calculation remain outstanding. The current dataset has limited verified writing catalogue coverage, documented above.

## Latest user-reported failure and catalogue update (30 November 2026)

- Fixed the estimate failure `Cannot read properties of undefined (reading 'trim')`. The script title input and its section heading shared `tf-script-title`; the helper selected the heading, so reading `.value` returned `undefined`. The heading now uses `tf-script-heading`; the input uses `tf-script-working-title`, and payload/restore/invalidation references use the input id.
- Added a customer-page regression assertion for the unique input id and removal of the colliding id.
- Added Mistral AI / Mistral API / Mistral Small 4 as a Script & Creative catalogue alternative. It is returned by the existing stage catalogue endpoint with an official, route-scoped USD token formula and source evidence. The checked rate is USD 0.15 per million input tokens and USD 0.60 per million output tokens; the catalogue importer is idempotent. Mistral's current official [pricing page](https://docs.mistral.ai/inference/pricing?currency=usd) and [model page](https://docs.mistral.ai/models/mistral-small-4-0-26-03) are the recorded sources.
- Existing stage-level provider selection and requirement tool filters remain in place: model offerings/routes/prices cascade from the selected provider, and non-model service cards can be filtered by their actual provider. No prices were added for services lacking first-party evidence.
- Verified that the added model is selectable from the Talking Flyer Script & Creative stage catalogue and its returned pricing record is marked verified.

## Completed in this pass

- Audited the current implementation against the Stage 2A, Stage 3A, Stage 3B, operation-costing, catalogue architecture and population reports, then verified the reported behavior against the live source paths and tests.
- Created [the audit and staged implementation plan](TALKING_FLYER_GUIDED_PRODUCTION_PLANNER_AUDIT_AND_PLAN.md).
- Improved requirement-level comparison cards in Talking Flyer:
  - Filters services by the item’s activity (for example, music vs sound effect vs voice narration).
  - Includes stage-mapped model choices for voice items as well as visual assets.
  - Shows one choice for each applicable model route and effective price record, rather than one ambiguous choice containing multiple prices.
  - Persists the selected price record and route so the existing resolver can validate the exact catalogue choice.
  - Displays available model capability records, evidence/verification, billing basis, and linked plan allowance details as advanced information.
  - Visually distinguishes the selected alternative.
- Added plan/allowance details to the existing stage catalogue response and selected tool price snapshot. These are additive fields; no schema migration or catalogue row change was made.
- Moved script token quantities behind an optional advanced-details disclosure, leaving the server’s documented estimate as the primary behavior.
- Added a stage-catalogue test that confirms price IDs and route metadata are returned for exact comparison selection.

## Verification

- Focused customer and stage-catalogue tests: **passed**, including the title-id regression and Mistral selectable-price test.
- Full Django suite: **240 passed**, including Video Generation regression coverage and the new Mistral catalogue test.
- `manage.py check`: **passed**.
- `manage.py makemigrations --check --dry-run`: **passed**, no changes detected.
- Python compilation: **passed**.
- `node --check static/js/talking_flyer.js`: **passed**.
- `git diff --check`: **passed**; only Git line-ending notices were emitted.
- Browser acceptance testing: **not performed**; browser automation tools are unavailable here.

## Remaining work before the overall project is complete

The comparison cards now select exact catalogue records, but they do not yet calculate a normalized cost for every alternative against each item’s requirements. The Stage 3B resolver still reports item price evidence/quantity gaps; it is not a complete item-cost calculation layer. The overall project therefore remains unfinished. The current task fixes the reported script estimate blocker and adds one researched writing provider; it does not complete every operation-specific comparison or cost line in the larger production-planner brief.

Continue using the stage gates in the audit plan. Remaining work includes:

1. Requirement-normalized comparison estimates that use the existing server pricing engine and disclose capability/unit differences.
2. Script journey simplification and writing-service alternatives where the catalogue contains eligible choices; current market data still has only one stage-mapped priced model and no active eligible writing subscription.
3. Storyboard usability fields and preserved save/relationship tests where needed.
4. Item-level visual, voice and audio amounts, including shared asset deduplication and native-audio exclusions.
5. Per-clip model alternatives estimated from actual planned durations/configurations.
6. Task-specific editing estimates.
7. Final operation-to-project-total reconciliation and alternative configuration estimates.

Catalogue gaps are documented in the audit plan. No prices, plans, allowances or capabilities were invented in this implementation slice. Existing unrelated workspace changes were preserved.
