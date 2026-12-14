# TASK 021 — Image & Visual Assets Completion Report

**Report date:** 4 December 2026

## Audit result

The existing Talking Flyer implementation already persisted visual assets, shared-asset relationships, scene relationships and separate variation rows. It also resolved catalogue selections to tools and models. The missing behavior was the item-cost calculation and quantity/sourcing contract, plus an item comparison presented as cards rather than a table.

No database migration was required. The existing `catalogue_selections[].assumptions` JSON contract was extended with sourcing method, required output quantity, variations and formula quantities.

## Implemented

- Added asset sourcing controls for existing/user-supplied assets, AI generation, stock/licensed assets, custom design, manual creation and other methods.
- Added required-output and scene-specific-variation quantity controls.
- Changed item catalogue alternatives to a proper selectable comparison table.
- Added server calculation for:
  - explicit zero/free prices;
  - existing/user-supplied assets with no external charge;
  - per-unit and per-1,000-unit tool prices;
  - fixed-project tool prices;
  - fixed-generation model prices;
  - formula-based model prices when all required formula quantities are supplied.
- Preserved shared assets and separate variation identities.
- Added item cost and stage cost aggregation for priced item selections.
- Kept missing, unverified and currency-unconvertible prices incomplete rather than substituting zero.
- Subscription access prices remain access costs and are not mistaken for per-image usage.

## Existing catalogue coverage

The implementation reuses the existing researched catalogue:

- OpenAI GPT Image 1.5 formula-backed API pricing;
- Canva Free and the Canva Visual Suite tool record;
- Pexels stock assets and the Pexels license record.

The OpenAI pricing page was rechecked on 4 December 2026. Canva and Pexels blocked automated fetches; their existing catalogue source URLs, evidence descriptions and verification dates remain unchanged rather than being re-researched or invented.

## Verification

Focused tests covering Talking Flyer asset resolution and pricing contracts pass:

- 23 tests passed.
- Django system check passed.
- Python syntax checks passed.
- JavaScript syntax check passed.
- `git diff --check` passed.

## Remaining limitations

- Formula-backed image prices require formula quantities from the interface; unsupported missing components remain incomplete.
- Resolution, quality and edit-specific dimensions are not inferred unless the selected record documents and exposes a formula quantity.
- Subscription allowances are not inferred without a numeric documented allowance.
- Currency conversion remains incomplete where no authoritative dated exchange rate exists.

## Follow-up: comparison and operation total (8 December 2026)

The asset comparison now follows the Script & Creative comparison table structure: selection, provider/offering, model and suitability, access route, subscription plan, billing and verified rate, estimated visual-asset cost, and sources/assumptions. The operation panel shows a simplified total from the selected, priced asset/service lines. A shared asset is counted once even when used in multiple scenes; each separate variation is another output. Unknown formula usage, allowance, or currency conversion keeps the affected amount incomplete instead of treating it as zero.

For a one-output, zero-variation USD example using the current catalogue:

| Provider / option | Billing basis | Simple total for one output | Billing consideration |
|---|---|---:|---|
| OpenAI GPT Image 1.5 API | USD 5 per million text-input tokens, USD 8 per million image-input tokens, and USD 32 per million image-output tokens | Incomplete from image count alone | Actual token usage is required; the calculator does not infer a fixed per-image charge. |
| Pexels stock asset | USD 0 per licensed asset | USD 0.00 | The Pexels license applies; separate rights may be needed for depicted people, brands, or trademarks. |
| Canva Free | USD 0 per month subscription access | No per-image total | A numeric included allowance is not recorded, so the subscription price is not treated as an unlimited free image rate. |

These are catalogue examples, not a quoted budget for an unspecified set of assets. The actual operation total depends on each asset's sourcing choice, required outputs, variations, selected provider, and any documented extra costs.

The draft-costing message was also made specific: it now distinguishes an empty normalized script, failed plan validation, an unexpected response, and a plan exceeding the 100-clip costing limit. For example, 501 words at 60 WPM with 5-second clips produce 101 clips, which the costing contract rejects; ordinary short scripts are not inherently invalid.
