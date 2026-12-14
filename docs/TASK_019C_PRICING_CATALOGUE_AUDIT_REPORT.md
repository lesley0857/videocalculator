# Task 019-C — Independent Pricing Catalogue Audit & Calculator Acceptance

**Completed:** 2026-11-23 (Africa/Lagos)  
**Scope:** local development SQLite database (`db.sqlite3`), pricing APIs, production cost engine, Video Generation and Talking Flyer calculators.  
**Verdict:** **PASS WITH OBSERVATIONS**. Core calculations, snapshots, API integration, and automated checks pass. The catalogue is incomplete for some requested providers and several current pricing dimensions; no unsupported entries were invented to fill those gaps.

## 1. Executive summary

The audit found and corrected a generated-seconds estimate crash, incorrect Runway Seedance minimum-charge multiplication, incorrect reference-video cap semantics, and stale Gemini Omni Flash Preview availability. Pricing formulas now validate decimal quantities and attempts, apply per-attempt limits and minimums, and preserve old prices as effective-dated history. The Talking Flyer UI now exposes formula quantity fields. Database and test evidence below reflect the local development database, not a production deployment.

## 2. Audit scope and method

Reviewed the Task 019-A architecture and Task 019-B implementation reports; formula schema/evaluator, pricing models and services, estimate API, catalogue importer, both calculator integrations, cost-engine and snapshot behavior; and current official provider references. Exercised the Runway route through the actual Video Generation estimate API. Reviewed the local catalogue census and ran focused and full Django tests. No live browser automation session was available, so browser click-through acceptance is not claimed.

## 3. Catalogue census

The local database contains 8 providers, 10 offerings, 7 access routes, 9 models, 45 capabilities, 45 evidence records, 150 model-price records, 0 operation-price records, 4 subscription plans, 1 credit package, 2 production tools, and 2 production-tool prices. There are 136 current-effective model-price records; the remainder are expired history or inactive records. The 150 model-price rows comprise 120 fixed-generation, 29 formula, and 1 per-second records. Of the formulas, 16 are current-effective, 12 are retained expired Seedance revisions, and one stale preview formula is inactive.

All 150 model prices are standard records: no promotional or custom entries are populated. Verification is 149 `officially_documented` and one `calculated_or_derived`. There are 5 fully verified models and 4 partially verified models, one of which is retired. Eight models remain active. Three active models are partial; one active model, Gemini Omni 1.1 Flash, currently has no active price.

The importer’s repeat dry run reported `created=0`, `updated=0`, `failed=0`, `incomplete=2`, and `unverified=4`. The incomplete records are the retired preview formula and an inactive legacy Omni per-second row; the four unverified/partial cases are retained with their verification state rather than silently promoted.

## 4. Formula implementation

Schema version 1 supports safe structured `linear` and `first_plus_additional` formulas. Quantity units include token classes, images, megapixels, audio/video seconds, and Runway credits. Formula components support required/optional quantities, minimum/maximum and capped quantities, increments, rounding, per-attempt billing, and minimum charges. Stored formulas are evaluated with allow-listed arithmetic, not arbitrary expression execution.

The evaluator now rejects invalid/non-finite quantities and non-positive, non-integer, or boolean attempt counts; validates min/max boundaries; checks maxima after rounding; handles zero optional quantities without charging a minimum quantity; and applies per-attempt maxima and minimum charges before/through attempt multiplication as configured. Existing formula records remain append-only; corrections are represented by new effective-dated revisions.

## 5. Independently checked provider rates

| Reference | Published reference checked | Audit result |
| --- | --- | --- |
| Runway Seedance 2.5 | 720p output 30 credits/sec plus 15 input/reference credits/sec; 80-credit generation minimum; $0.01/credit; combined reference-video input cap 30 seconds | Correct route and rate basis. The old formula applied the minimum only once and did not express per-generation reference limits; corrected in a new revision. [Runway Dev pricing](https://docs.dev.runwayml.com/guides/pricing/) |
| Runway Kling 3 Standard | 9 credits/sec without generated audio; 13 with audio | Reference reviewed; no Kling catalogue record was added. [Runway Dev pricing](https://docs.dev.runwayml.com/guides/pricing/) |
| ElevenLabs TTS v3 / Flash-Turbo | $0.10 / $0.05 per 1,000 characters | Official rates imply $1.00 / $0.50 for 10,000 characters. These supersede the audit prompt’s illustrative $0.80 / $0.40 expectation. Current two production-tool prices match official rates. [ElevenLabs API pricing](https://join.elevenlabs.io/api/developer-api-5) |
| OpenAI GPT Image 1.5 | $5/MTok text input, $8/MTok image input, $32/MTok image output; cached input rates and quality/resolution image pricing also documented | Current formula records the basic token classes but do not yet represent cached input and per-image quality/resolution pricing. [Official model documentation](https://developers.openai.com/api/docs/models/gpt-image-1.5) |
| Anthropic Claude Sonnet 4.6 | $3/MTok input, $15/MTok output, cache-write/read classes | Populated formula classes and published basis agree. [Official model/pricing page](https://platform.claude.com/docs/en/models/sonnet-4-6/overview) |
| Google Gemini Omni 1.1 Flash | $1.50/MTok input, $9/MTok text output, $17.50/MTok video output | Official rates were checked, but the current active model has no active formula row. No new row was added in this audit. [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) |
| OpenAI GPT Realtime 2.1 | Text, audio, image, and cached input classes | Existing formula classes were checked against official published rates. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing) |

Sources were checked on 2026-11-23 and may change. Pricing values are API reference prices; actual charges can differ by route, region, resolution, usage, subscription, taxes, and provider changes.

## 6. Runway reference calculations

The actual Video Generation estimate API was exercised on the Runway route with a $0.01/credit package:

| Request | Expected and observed |
| --- | --- |
| One 5-second 720p generation | 150 credits = $1.50 |
| Same generation plus 10 seconds of reference video | 300 credits = $3.00 |
| Two separate 1-second generations, each subject to 80-credit minimum | 160 credits = $1.60 |

The last case proves that minimum charges apply to each request rather than once to the aggregate. Requests also preserve route identity so Runway Dev pricing is not presented as direct ByteDance API pricing.

## 7. Catalogue evidence, history, and stale records

Pricing records carry their source, verification status, and effective dates. The correction closed the prior 12 Seedance formula rows at the correction timestamp and created 12 append-only corrected revisions. Existing saved estimates retain their original formula/pricing snapshots. Six future-dated Task 019-B review timestamps were corrected to the recorded audit time; unrelated historical evidence dates were not rewritten.

The Gemini Omni Flash Preview record was retired because Google’s official deprecation notice gives its shutdown date as 2026-10-22. Its pricing row and formula were deactivated while preserving history. The older preview formula’s original pricing citation pointed to the current Omni 1.1 pricing page, which does not itself establish the exact retired preview model’s price; it is inactive and should not be treated as current evidence. [Google deprecations](https://ai.google.dev/gemini-api/docs/deprecations)

The 45 evidence rows support models/capabilities; individual pricing rows additionally embed their pricing source fields. This is not a fully normalized standalone evidence-to-price catalogue.

## 8. Subscription and credit economics

The cost engine has automated coverage for subscription allowance allocation versus marginal cash, overage, absent allowances, allocated balances/add-ons, currency conversion, and missing/stale FX. The current catalogue has four plans (ChatGPT Plus, Claude Pro, Canva Pro annual, CapCut Pro), but all are inactive and carry no included usage allowance; their terms are empty. There is one Runway credit package at 1 CRD = $0.01. Consequently, no live subscription unit economics can be calculated from populated plan data. Subscription list prices and allowances were not inferred or fabricated.

## 9. Calculator integration

Video Generation accepts formula quantities through the estimate endpoint and derives generation count and generated seconds from its planned scenes/requests. Its current acceptance test covers route-specific Runway math and saved estimate snapshots. Talking Flyer renders formula component quantities and units, shows required/optional and per-attempt context, and submits quantities for selected formula prices; derived quantities are excluded from customer input. Both calculators continue to use the shared pricing/costing service.

The available automated tests and JavaScript parser checks do not establish visual layout, keyboard behavior, or browser interaction quality. No browser automation was exposed in this session, so manual browser acceptance remains outstanding.

## 10. Snapshot and immutability acceptance

The Runway API acceptance test saves an estimate, changes/deactivates the active catalogue price, and asserts that the saved formula/pricing snapshot remains unchanged. Formula model validation and tests also cover immutable formula records and reject arbitrary expression content. Catalogue corrections use dated revisions and deactivation rather than overwriting historical estimate inputs.

## 11. Corrective changes applied

- Fixed estimate-service initialization of duration and assigned scene counts before derived formula quantities are calculated.
- Defined generated seconds per request so `per_attempt` applies the Runway minimum separately to each generation.
- Added formula validation for decimal and boundary cases, positive integer attempts, zero optional values, rounding limits, and per-attempt minimums.
- Corrected the Runway Seedance formula as 12 append-only effective-dated revisions, including per-request output/reference limits and per-generation 80-credit minimum.
- Retired the shut-down Gemini Omni Flash Preview model/prices while keeping historical records.
- Corrected Task 019-B future-dated formula/evidence timestamps.
- Added formula quantity fields and context to the Talking Flyer calculator.
- Added a route-level Runway API acceptance test including saved snapshot immutability.

## 12. Automated verification

- Focused pricing, cost engine, Video Generation, API, Talking Flyer, and registry tests: **90 passed**.
- Full Django suite: **217 passed**; system check found no issues.
- `manage.py check`: passed, no issues.
- `manage.py makemigrations --check --dry-run`: passed, no changes detected.
- `node --check static/js/production_cost.js`: passed.
- `node --check static/js/talking_flyer.js`: passed.
- `git diff --check`: unavailable because Git rejected the repository as dubious ownership (repository owner SID differs from current account); no repository trust setting was changed.
- Catalogue importer dry-run after apply: 0 creates, 0 updates, 0 failures.

## 13. Known limitations and unresolved gaps

1. Gemini Omni 1.1 Flash is active but has no current price formula; official pricing exists, but applying new catalogue coverage was outside the narrow correction-only scope.
2. No direct Kling, BytePlus Seedance, FLUX.2 Pro, or current Kling price records are populated. Reference rates reviewed are not equivalent to catalogued provider routes.
3. GPT Image 1.5 lacks cached-token and image quality/resolution price options in its formula representation.
4. Zero operation-price rows, no populated promotional/custom model prices, and no active subscription allowances limit broader workflow economics.
5. No browser click-through acceptance was possible in this environment.
6. `git diff --check` could not run because the current Windows account does not own the repository; Git suggested a global safe-directory setting, which was not applied.

## 14. Recommended follow-up

Prioritize adding source-verified Gemini Omni 1.1 and current Kling/BytePlus/FLUX routes in a separately scoped catalogue population task; extend image formulas for cached and per-image quality/resolution rates; populate subscription and operation economics only from verified terms; then perform browser acceptance for both calculators. Recheck provider sources before each import because rates and deprecations change.

## 15. Final acceptance status

**PASS WITH OBSERVATIONS.** Formula math, Runway route estimates, snapshot preservation, calculator API coverage, focused tests, full test suite, system checks, migration drift check, and JavaScript syntax checks pass. Production deployment and live browser interaction were not exercised.
