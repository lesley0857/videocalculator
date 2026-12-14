# Talking Flyer Script & Creative Costing Completion Report

**Updated:** 4 December 2026 (Africa/Lagos)

## Initial problems and root causes

- Script & Creative did not separately capture the original brief/prompt, the writing service, the resulting script title, completed revision count, and planned refinement assumptions.
- Its model selector used the generic video-generation stage, so it could return video models instead of scriptwriting catalogue records.
- Historical and future writing costs were not isolated. The estimate did not expose a distinct reconstructed historical estimate and a separate future refinement estimate before leaving the operation.
- The operation panel showed only a stage amount and omitted the detailed writing model, route, pricing basis and formula usage that explain the amount.
- The existing catalogue is incomplete for this specialty. Missing catalogue prices and inactive plans mean some otherwise selectable choices must remain visibly incomplete.

## Implementation

Script & Creative now has a dedicated catalogue selection group scoped to `script_creative_development` and `scriptwriting-creative-development`. It dynamically retrieves the specialty's providers, offerings, routes, plans, model versions and applicable prices from the existing APIs. The separate Video Generation calculator and the other Talking Flyer operations retain their existing workflows.

The stage also presents a server-generated comparison table. Every active, effectively priced API model/route is a separate radio-selectable row. Entering or changing the script, requested changes, production requirements or revision rounds refreshes the comparison estimates. Selecting a row restores its provider, offering, route, model and price references through the existing catalogue selectors; the server validates those references again during final estimation. Published consumer plans and offering notes are shown separately so subscription access prices are not mistaken for per-script rates.

The form captures the project idea/brief, original prompt, optional context, resulting script title and text, completed revision rounds, planned refinement description and rounds, and per-section token quantity overrides. Script text and word count remain part of the existing narration workflow. The request contract validates and persists the new fields in the existing estimate snapshot; no new database table or migration was introduced for these inputs.

The comparison and final estimate use effective-dated catalogue rates and Decimal calculations. The comparison estimates input from the entered script, production requirements and requested changes; estimates output from the script; and applies revision rounds. A configurable `TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD` assumption (default 1.33) is recorded with the estimate. Cache-token quantities are not assumed to be ordinary input tokens. Final estimate formula quantities use the same text-token classification, and user-supplied token assumptions remain available in the advanced controls. The estimate is explicitly described as reconstructed, not an observed transaction.

Historical initial creation and completed revisions are calculated separately. Planned refinement uses the same pricing engine in an isolated projection and is excluded from the current project total. A selected script model cannot be combined with a second scriptwriting tool in the same estimate, avoiding duplicate charges. Manual or already-existing scripts show no AI generation charge; manual writing labour/expenses are represented through the existing stage cost inputs.

Before moving from Script & Creative, the user sees the server-returned stage total and separate historical initial, revision and future-refinement sections. Each available line identifies the writing service/model, offering, access route or plan, catalogue pricing method, estimate amount, token quantities and whether usage is text-estimated or user-supplied. Missing price/usage data stays marked incomplete; explicit catalogue zeroes remain distinct. Changing script assumptions or selections invalidates and refreshes the estimate, and navigation waits for the estimate response and a user review action.

The project total includes historical script costs once. Future refinement is displayed separately, so it is not silently charged as completed work. Existing shared asset and native audio costing paths are not changed by this operation-specific work.

## Catalogue coverage and limitations

The researched catalogue importer has been applied. It now exposes active scriptwriting API model/route choices for OpenAI, Anthropic, Google and Mistral AI, with official model/pricing source URLs, verification dates, model descriptions and token-rate formulas. Global and EU Mistral routes are distinct options. The live comparison returned 68 priced model/route rows across those four providers.

Published consumer access plans are recorded with their real prices, currency, billing period, terms/limits notes, source and verification date where the official source exposed a price: ChatGPT Free/Plus/Pro 100/200/500; Claude Free/Pro monthly/Pro annual/Max/Ultra; and Le Chat Free/Pro/Team. These are access prices, not per-script usage charges. They are presented separately from the API model rows; exact model-level eligibility in consumer apps is not inferred where official plan documentation does not establish it.

The localized Google AI Plans page for Nigeria listed Google AI Plus, Pro and Ultra and their model access, but rendered no monthly price amounts. Those price records are intentionally absent; the package details disclose the limitation. OpenAI Go and Mistral Enterprise likewise have no numeric plan record where the checked official page did not publish an amount. Free allowances, model limits and overages are shown only as qualitative notes when official pages do not publish fixed quantities. Subscription allocation and marginal per-script usage for these consumer plans are not established.

The selectable calculated estimates cover model/route combinations with effective verified usage pricing. Consumer plan products whose exact model/plan eligibility or per-script allocation is not verified remain informational rather than being presented as priced model/route choices. Provider-credit-denominated estimates remain incomplete unless a verified cash conversion is available. These are explicit coverage limits, not zero-cost assumptions.

## Files changed for this task

- `apps/pricing/contracts.py` — validates and returns Script & Creative assumptions.
- `apps/pricing/services.py` — derives and validates text-based formula quantities, separates historical and future writing costs, and keeps future costs out of the production total.
- `apps/pricing/scriptwriting.py`, `apps/pricing/views.py`, and `apps/pricing/urls.py` — calculate and serve server-side provider comparison estimates.
- `apps/pricing/management/commands/populate_researched_catalogue.py` — stores officially sourced model rates, consumer plan prices and documented package limitations.
- `apps/pricing/engines/production_cost.py` — keeps script components out of video clip/duration totals while retaining their priced model lines.
- `apps/calculators/views.py` — keeps scriptwriting models out of video model specialty choices.
- `templates/calculators/talking_flyer.html` — provides the operation-specific script and costing inputs.
- `static/js/talking_flyer.js` and `static/css/talking_flyer.css` — render the provider comparison table, refresh estimates, restore selected references and present detailed cost lines.
- `apps/pricing/tests/test_scriptwriting.py` — covers automatic price calculation, cache-token exclusion, input validation, plan evidence and package notes.

The workspace contained unrelated uncommitted Stage 3 changes before this task. They were preserved; the file list above identifies the files this task specifically extended, not every pre-existing dirty file.

## Verification

- Focused scriptwriting tests: **3 passed**.
- `manage.py check`: **passed**.
- Catalogue importer dry run: **passed**; researched catalogue then applied successfully.
- Applied-catalogue runtime check: **4 providers, 68 priced model/route options, 15 published plan records**.
- Pylance Python syntax checks, Python compilation and `node --check static/js/talking_flyer.js`: **passed**.
- `git diff --check`: **passed**; Git emitted line-ending conversion notices only.
- Browser check: script entry displayed 68 comparison rows; a model row was selected and restored to the provider/model/route/price controls; two revision rounds and requested modifications updated the estimate; the selected row remained identifiable; the final stage estimate reflected revisions and no longer treated cache tokens as input tokens.

## Remaining limitations

Scriptwriting estimates remain modeled usage estimates, not actual external transactions. A service without an effective applicable price remains incomplete and is never displayed as free. The subscription/model eligibility, localized prices, exact quotas, overages and per-script allocation gaps above require further first-party evidence before those options can be offered as priced selectable combinations.
