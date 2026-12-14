# Task 019-B — Pricing Formula and AI Catalogue Completion

**Completed:** 2026-11-23  
**Catalogue scope:** local development SQLite database (`db.sqlite3`)  
**Research checked:** 2026-11-23; source pages can change after this date.

## Result

Task 019-B is implemented and the researched entries have been applied to the local catalogue. The calculator can now represent and estimate safe, structured usage formulas alongside the existing fixed, per-second, generation, and credit pricing methods. It preserves provider route identity, exposes the required quantity inputs, and snapshots the formula and evidence used by an estimate.

The importer created 47 records on its first applied run. A follow-up dry run created 0 records and reported 2,077 existing rows skipped, confirming that the import is repeatable without replacing existing catalogue rows. It reported `failed=0`, `incomplete=1`, and `unverified=4`. The incomplete flag is from a pre-existing inactive Gemini Omni price row; the four unverified records are newly added models retained at partial verification status because they are preview or documentation-limited entries.

## Formula pricing

`apps/pricing/formulae.py` defines schema version 1. It supports decimal-safe linear and first-unit-plus-additional components; minimum charges; minimum, maximum and capped quantities; increments and rounding; optional quantities; and per-attempt billing. The evaluator uses an allow-list of operations and does not execute stored expressions. Missing required quantities produce an incomplete estimate instead of being silently treated as zero.

`ModelPricing` stores the formula specification and uses dedicated formula method/unit values. Model validation checks the schema, scalar and formula fields, and append-only immutability. Migrations `0011` and `0012` add the formula fields and the effective-record/plan-term structure.

The production-cost engine calculates component-level details and handles both fiat prices and Runway credits. The estimate API accepts customer quantity values only for selected formula prices, rejects unsupported keys and invalid decimals, and derives quantities such as generation requests and generated seconds from the planned production. Formula definitions, selected routes, pricing evidence and plan terms are included in estimate snapshots. The calculator UI renders required formula inputs and displays their resulting cost lines.

## Catalogue additions

The import includes six distinct model records and 17 formula prices. Direct provider API prices and aggregator prices are represented as separate access routes. For example, Seedance remains owned by ByteDance while the price and credit valuation apply to the Runway Dev API route.

| Provider and model | Route and formula coverage |
| --- | --- |
| OpenAI GPT Image 1.5 | Direct API text, image-input, and image-output tokens |
| Anthropic Claude Sonnet 4.6 | Direct API input/output tokens and cache-write/read token classes |
| Google Gemini Omni Flash Preview | Direct Gemini API multimodal input and text/video output tokens; marked preview/partial |
| OpenAI GPT Realtime 2.1 | Direct API text, image, and audio token classes, including cached input |
| ByteDance Seedance 2.5 | Runway Dev API route; output seconds plus capped input/reference-video seconds, resolution-specific credit rates and minimum charge |
| ElevenLabs Scribe v2 | Direct ElevenAPI transcription priced by audio hour |

GPT Image 1.5 is recorded at USD 5 per million text-input tokens, USD 8 per million image-input tokens, and USD 32 per million image-output tokens, following [OpenAI’s official model documentation](https://developers.openai.com/api/docs/models/gpt-image-1.5). Other researched rates use official pricing references: [Claude model and pricing documentation](https://platform.claude.com/docs/en/models/sonnet-4-6/overview) and [Anthropic API pricing](https://platform.claude.com/docs/en/about-claude/pricing); [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing); [OpenAI API pricing](https://platform.openai.com/pricing/); [Runway Dev pricing](https://docs.dev.runwayml.com/guides/pricing/) and [model guide](https://docs.dev.runwayml.com/guides/models/); and [ElevenLabs API pricing](https://elevenlabs.io/pricing/api).

These are catalogue reference rates, not guarantees of a final invoice. Token counts, resolution, route, region, subscription terms, credit packages, taxes, and provider changes affect actual charges. The Runway records model the published Dev credit prices; they do not represent direct ByteDance API pricing.

## Effective-dated pricing and plans

Pricing records can now distinguish standard, promotional and custom records while retaining effective dates and promotion labels. Subscription plans accept validated structured terms for rollover, expiry, seats, concurrency, commercial use, restrictions, and operation-credit consumption. The relevant metadata is exposed through the API and admin. These terms are descriptive catalogue information; this change does not implement provider-side entitlement enforcement.

## Database application

The database target was confirmed as SQLite at the project-local `db.sqlite3`. Migrations were applied there, followed by the transactional catalogue import. Existing records are not overwritten by this importer: stable identity keys are used, existing rows are skipped, and the command rolls back on import failure. The import command defaults to a rollback-only dry run; `--apply` is required to persist records.

## Verification

- `manage.py check`: passed.
- `manage.py makemigrations --check --dry-run`: passed; no model changes remain without migrations.
- Focused pricing, formula, calculator, and registry tests: 75 passed.
- Full Django suite: 210 passed.
- `node --check static/js/production_cost.js`: passed.
- `git diff --check`: passed.
- Catalogue apply: 47 records created, no failures; repeat dry run: 0 created.

No live browser session was available for manual click-through acceptance. The formula calculator integration is covered by Django/API tests and JavaScript syntax validation.
