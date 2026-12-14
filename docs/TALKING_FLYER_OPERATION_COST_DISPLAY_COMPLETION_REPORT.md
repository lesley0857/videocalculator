# Talking Flyer Operation Cost Display Completion Report

## Root cause

The existing operation estimate UI called the authoritative estimate endpoint, but its refresh path returned immediately until a clip plan existed. The plan was normally created in the later Video & Clips operation, leaving Script, Visual Assets, and Voice & Audio without estimates. In addition, stage navigation did not wait for a pending estimate response. The endpoint also did not include the Stage 3B per-item catalogue resolutions in its preview response.

## Implementation

- The Script stage now creates a draft clip plan from the chosen duration and current script before requesting the existing server-side estimate. Users can revise that plan later in Video & Clips.
- Next and skip controls wait for a current estimate. When selections have changed, the first action refreshes the estimate and leaves the user on the operation for review; a subsequent action advances.
- Operation panels display the stage total, currency, pricing basis, cost components, and selected requirement item resolutions. Incomplete amounts are identified as incomplete, with known lines retained. Explicit catalogue zero-price records display zero. A requirement item is marked as included in an existing tool total only when tool, stage, price record, and quantity match, preventing duplicate charges.
- Requirement selections and tool quantities are saved before preview calculation. Blank usage quantities for selected usage prices are incomplete; a user-entered quantity of zero remains an explicit zero.
- The estimate endpoint now resolves Talking Flyer requirement items for previews using the existing Stage 3B resolver. The Video Generation estimate path is not changed.
- No schema or migration changes were needed. Historical estimate snapshots are not rewritten.

## Files changed for this task

- `static/js/talking_flyer.js` — stage refresh, review-before-advance, item breakdown rendering, quantity input handling.
- `apps/pricing/views.py` — passes the session's Talking Flyer requirements into the existing preview calculation.
- `apps/pricing/item_costing.py` — exposes item name and operation stage in resolver output.
- `apps/pricing/services.py` — returns item resolutions in previews and preserves incomplete/explicit-zero semantics without double-counting.
- `apps/pricing/engines/production_cost.py` — treats a missing required Talking Flyer usage quantity as incomplete.
- `apps/calculators/tests/test_talking_flyer_customer.py` — preview and item-resolution regression coverage.
- `apps/pricing/tests/test_cost_engine.py` — missing usage quantity is not represented as zero.

## Verification

- Full Django test suite: **237 tests passed**. This includes the existing Video Generation tests.
- `manage.py check`: passed, no issues.
- `manage.py makemigrations --check --dry-run`: passed, no model changes detected.
- `node --check static/js/talking_flyer.js`: passed.
- `git diff --check`: passed. Git emitted line-ending notices for existing working-tree files; no whitespace errors were reported.
- Browser acceptance: **not run**. Browser automation tooling and an installed browser driver were unavailable in this environment.

## Remaining limits

Requirement selections whose effective catalogue rate or usable amount is absent remain visibly incomplete; this work does not invent prices or add another pricing engine. Item-level amounts are included in operation totals only when the existing production engine can account for them directly or an exact matching tool-usage line already covers them. The user can still see the selected item's recorded rate and why its amount is incomplete.
