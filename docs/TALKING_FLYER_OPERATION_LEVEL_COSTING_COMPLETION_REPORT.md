# Talking Flyer Operation Costing Implementation Report

**Updated:** 24 November 2026 (Africa/Lagos)

## Changes made in this pass

- Added an operation estimate panel to Script & Creative, Image & Visual Assets, Voice & Audio, Video Generation & Clip Planning, and Editing & Finishing in the Talking Flyer interface.
- After clip planning, relevant changes trigger a debounced request to the existing Django estimate endpoint. Panels display the returned stage total, currency, pricing status, billable quantities, and missing information. They do not calculate provider prices in JavaScript.
- Added responsive styling for the panels. Changes were limited to the Talking Flyer template, its JavaScript and stylesheet, and this report.

## Existing architecture reused

- `StageCatalogueView` serves active, stage-mapped tools and video models from the database-backed catalogue.
- Provider tool usage and subscription allocation, model pricing, optional services, overheads, foreign exchange, and project totals are resolved by the existing pricing services and `ProductionCostEngine`.
- Estimate responses include per-stage cost components and statuses. Missing prices keep the estimate incomplete.
- Saved estimates use the existing immutable input/result snapshots.

## Current workflow coverage

The Talking Flyer already has stage catalogue retrieval for Script & Creative, Visual Assets, Voice & Audio, Video Generation, and Editing. Video models use the provider/offering/access-route/model cascade. Other operations currently show database-backed production tool cards with subscription, usage price, quantity, and subscription allocation inputs. Audio also supports configured optional service pricing. The new panels show costs returned by the server for each of these stage groupings.

## Verification

- `node --check static/js/talking_flyer.js`: passed.
- `.venv\\Scripts\\python.exe manage.py check --settings=videocalculatorproject.settings.development`: passed, 0 issues.
- `.venv\\Scripts\\python.exe manage.py makemigrations --check --dry-run --settings=videocalculatorproject.settings.development`: passed, no changes detected.
- Full Django test suite: passed, **226 tests**, with the project virtualenv (`manage.py test --settings=videocalculatorproject.settings.development --verbosity 0`). The test runner also reported 0 system-check issues.
- Browser verification and screenshots: not performed. Playwright and discoverable Edge/Chrome/Chromium executables were unavailable in the environment.

## Remaining work and limits

This implementation does **not** yet satisfy the full requested scope. In particular:

- Non-video production tools are not yet presented as the same provider → offering → access route → plan → model/agent cascade used for video models.
- Script-derived character, scene, voice, consistency, music, sound-effect, and animation suggestions have not been implemented as structured editable requirements.
- Visual asset classes and per-asset generation attempts/specifications are not modeled in the operation UI.
- Voice/audio-specific production inputs and attempts are not derived from script requirements. Existing tool usage quantity remains a generic user-entered value.
- Operation-level manual override with separate catalogue and effective values is not implemented. Existing manual labour and expense inputs are additive cost assumptions, not overrides.
- The estimate panel uses stage-level totals and currently requires clip planning before it can request a calculation. It does not provide a standalone estimate without a valid estimate payload.
- Subscription plan selection is available for existing production tool pricing records, but the non-video tool UI does not yet expose the full canonical plan catalogue fields and comparison behavior requested.
- Desktop/mobile browser verification, screenshots, and operation-specific quantity/formula tests remain outstanding.

No provider prices, plans, capabilities, models, or agents were added or fabricated in this pass. Do not treat this report as evidence that all acceptance criteria have been completed.
