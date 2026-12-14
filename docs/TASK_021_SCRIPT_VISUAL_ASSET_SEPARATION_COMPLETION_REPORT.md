# TASK 021 - Scriptwriting and Visual Asset Separation

**Report date:** 4 December 2026

## Audit

The Scriptwriting operation and Image & Visual Assets operation shared a single production-requirements card. The card mixed characters, scenes, voices, assets and audio on the script stage. That relationship was removed from Operation 1; the inventory is now split across the later operations.

Existing data persistence and item-cost resolution were reused. No migration or new catalogue registry was introduced.

## Implemented

### Operation 1: Scriptwriting and Creative Development

- Removed the general production-requirements card.
- Removed script-stage character, scene, voice, visual-asset and audio record controls.
- Removed script-stage confirmation of a general production breakdown.
- Preserved script input, narration timing, revision controls, provider/model/route comparisons and server-calculated script estimates.

### Operation 2: Image & Visual Assets

- Added characters and people, scenes and environments, and visual asset inventory fields.
- Reused per-asset shared/variation identity and catalogue selection persistence.
- Reused per-asset sourcing controls and selectable provider/model/route comparison table.
- Reused server-side per-unit, fixed, formula, free and existing-asset calculations.
- Preserved scene relationships and variation-of relationships.

### Operation 3: Voice & Audio

- Moved voice/dialogue and music/sound-effect record controls to Voice & Audio Production.
- Preserved native-audio, separate-tool and existing/manual audio choices.

## Pricing limitations

- Missing/unverified prices remain incomplete.
- Subscription access costs are not represented as per-image usage.
- Formula-backed image quantities require supplied formula components.
- Canva and Pexels automated research remains limited by official page access; existing catalogue evidence is retained.

## Verification

Run after implementation:

- Focused Talking Flyer customer tests.
- Django system check.
- JavaScript syntax check.
- `git diff --check`.

Browser acceptance has not been claimed and should be run in a browser environment before final acceptance.
