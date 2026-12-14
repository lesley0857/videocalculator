"""Typed, read-only resolution of Talking Flyer requirement items to catalogue prices.

This module prepares evidence for later item-cost calculations. It deliberately does
not calculate operation costs or alter the existing clip/component contract.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import TypedDict

from django.core.exceptions import ValidationError

from apps.calculators.models import (
    FlyerAudioRequirement, FlyerVisualAsset, FlyerVoice,
    TalkingFlyerProductionRequirements,
)
from apps.pricing.models import ModelPricing, ProductionToolPricing
from apps.pricing.services import _effective, _evidence, _pricing_snapshot, get_model_pricing_for_version
from apps.video_registry.models import Provider, VideoModel
from apps.video_registry.services import validate_catalogue_selection


class QuantityAssumptions(TypedDict, total=False):
    quantity: str | None
    billable_quantity: str | None
    billing_unit: str | None
    quantity_source: str
    sourcing_method: str
    formula_quantities: dict
    total_variations: str | None
    requested_configuration: dict
    planned_attempts: int | None
    actual_attempts: int | None
    successful_attempts: int | None
    failed_attempts: int | None
    allowance: dict


class ResolvedFlyerItem(TypedDict):
    calculator: str
    workflow: str
    requirements_id: str
    item_type: str
    item_id: str
    item_name: str
    stage_id: str
    operation: str
    relationships: dict
    catalogue_selection: dict | None
    resolved_catalogue: dict | None
    pricing: dict | None
    assumptions: QuantityAssumptions
    resolution_status: str
    incomplete_reason: str | None


def _decimal(value, field):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f'{field} must be a non-negative decimal quantity.')
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{field} must be a non-negative decimal quantity.')
    if not result.is_finite() or result < 0:
        raise ValueError(f'{field} must be a non-negative decimal quantity.')
    return str(result)


def _attempts(selection, assumptions):
    out = {}
    for name in ('planned_attempts', 'actual_attempts', 'successful_attempts', 'failed_attempts'):
        value = assumptions.get(name, selection.get(name))
        if value is None:
            out[name] = None
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < (1 if name in ('planned_attempts', 'actual_attempts') else 0):
            raise ValueError(f'{name} must be a valid non-negative integer attempt count.')
        out[name] = value
    actual, succeeded, failed = out['actual_attempts'], out['successful_attempts'], out['failed_attempts']
    if (succeeded is not None or failed is not None) and actual is None:
        raise ValueError('actual_attempts is required when successful or failed attempts are supplied.')
    if actual is not None and ((succeeded is not None and succeeded > actual) or
                               (failed is not None and failed > actual)):
        raise ValueError('Successful or failed attempts cannot exceed actual_attempts.')
    if actual is not None and succeeded is not None and failed is not None and succeeded + failed != actual:
        raise ValueError('successful_attempts plus failed_attempts must equal actual_attempts.')
    return out


def _tool_snapshot(row):
    return {'id': str(row.pk), 'tool_id': str(row.tool_id), 'cost_type': row.cost_type,
        'method': row.method, 'rate': str(row.rate), 'currency': row.currency, 'unit': row.unit,
        'included_quantity': str(row.included_quantity) if row.included_quantity is not None else None,
        'subscription_plan': ({'id': str(row.subscription_plan_id), 'name': row.subscription_plan.name,
            'period': row.subscription_plan.period,
            'included_quantity': str(row.subscription_plan.included_quantity) if row.subscription_plan.included_quantity is not None else None,
            'included_unit': row.subscription_plan.included_unit or None,
            'allowance_numeric': row.subscription_plan.included_quantity is not None}
            if row.subscription_plan_id else None),
        'effective_from': row.effective_from.isoformat(),
        'effective_until': row.effective_until.isoformat() if row.effective_until else None,
        'verification_status': row.verification_status, 'evidence': _evidence(row)}


def _selection_and_catalogue(record, key, stage, activity, at):
    selection = record.catalogue_selections.get(key)
    if selection is None:
        return None, None, None, None
    if not isinstance(selection, dict):
        raise ValueError('Stored catalogue selection is invalid.')
    entity_type, entity_id = selection.get('entity_type'), selection.get('entity_id')
    specialty_slug = {'visual_assets': 'image-visual-asset-creation',
        'voice_narration': 'voice-narration', 'voice_replacement': 'voice-narration',
        'music': 'music-sound-effects', 'sound_effects': 'music-sound-effects'}.get(activity)
    if entity_type == 'tool':
        from apps.pricing.models import ProductionTool
        try:
            tool = ProductionTool.objects.select_related('provider', 'offering').get(
                pk=entity_id, is_active=True, provider__status=Provider.Status.ACTIVE)
        except (ProductionTool.DoesNotExist, ValueError, ValidationError):
            raise ValueError('Selected production tool is inactive or unavailable.')
        if tool.offering_id and not tool.offering.is_active:
            raise ValueError('Selected production tool offering is inactive.')
        raw_assumptions = selection.get('assumptions')
        selected_source = raw_assumptions.get('sourcing_method') if isinstance(raw_assumptions, dict) else None
        compatible_activities = {activity}
        if activity == 'visual_assets':
            compatible_activities = {
                'ai_generated': {'visual_assets', 'image_generation'},
                'stock': {'visual_assets', 'stock_assets'},
                'custom_design': {'visual_assets', 'custom_design'},
            }.get(selected_source, {'visual_assets'})
        if (stage not in tool.production_stages or 'talking_flyer' not in tool.calculator_types or
                not compatible_activities.intersection(tool.activities)):
            raise ValueError('Selected production tool is incompatible with this item operation.')
        if str(tool.provider_id) != str(selection.get('provider_id')) or str(tool.offering_id or '') != str(selection.get('offering_id') or ''):
            raise ValueError('Selected production tool provider or offering does not match.')
        validate_catalogue_selection(specialty_slug=specialty_slug,
            provider_id=selection.get('provider_id'), offering_id=selection.get('offering_id'), at=at)
        prices = list(_effective(ProductionToolPricing.objects.filter(tool=tool).select_related('subscription_plan'), at))
        if selection.get('pricing_record_id'):
            prices = [p for p in prices if str(p.pk) == str(selection['pricing_record_id'])]
            if not prices:
                raise ValueError('Selected production tool pricing record is inactive or unavailable for this date.')
        for price in prices:
            plan = price.subscription_plan
            if plan and (not plan.is_effective(at) or plan.provider_id != tool.provider_id or
                    (tool.offering_id and plan.provider_offering_id != tool.offering_id)):
                raise ValueError('Production-tool price references an incompatible or inactive subscription plan.')
        pricing = _tool_snapshot(prices[0]) if len(prices) == 1 else None
        reason = None if pricing else ('No effective production-tool price exists.' if not prices else 'Multiple effective tool prices apply; explicit pricing selection is required.')
        catalogue = {'entity_type': 'tool', 'entity_id': str(tool.pk), 'name': tool.name,
            'provider_id': str(tool.provider_id), 'provider_name': tool.provider.name,
            'offering_id': str(tool.offering_id) if tool.offering_id else None,
            'offering_name': tool.offering.name if tool.offering_id else None,
            'pricing_options': [_tool_snapshot(price) for price in prices]}
        return selection, catalogue, pricing, reason
    if entity_type == 'model':
        try:
            model = VideoModel.objects.select_related('provider').get(pk=entity_id,
                status=VideoModel.Status.ACTIVE, provider__status=Provider.Status.ACTIVE)
        except (VideoModel.DoesNotExist, ValueError, ValidationError):
            raise ValueError('Selected model or provider is inactive or unavailable.')
        if stage not in model.production_stages or 'talking_flyer' not in model.calculator_types:
            raise ValueError('Selected model is incompatible with this item operation.')
        resolved = validate_catalogue_selection(specialty_slug=specialty_slug,
            provider_id=selection.get('provider_id'),
            offering_id=selection.get('offering_id'), route_id=selection.get('access_route_id'),
            plan_id=selection.get('subscription_plan_id'), model=model, at=at)
        route = resolved.get('route')
        workflow = None
        selected_price_id = selection.get('pricing_record_id')
        if selected_price_id:
            selected_price = ModelPricing.objects.filter(
                pk=selected_price_id, video_model=model).select_related('workflow').first()
            workflow = selected_price.workflow if selected_price else None
        if workflow is None:
            workflow_slug = 'image-generation' if stage == 'image_visual_assets' else 'audio-to-audio'
            workflow = model.workflows.filter(slug=workflow_slug, is_active=True).first()
        configuration = selection.get('configuration') or {}
        if not isinstance(configuration, dict):
            raise ValueError('Selected image configuration must be an object.')
        pricing_record = get_model_pricing_for_version(model, workflow, at,
            selection.get('pricing_record_id'), configuration, route)
        pricing = _pricing_snapshot(pricing_record) if pricing_record else None
        reason = None if pricing else 'No effective model price exists for the selected route.'
        catalogue = {'entity_type': 'model', 'entity_id': str(model.pk), 'name': model.name,
            'version': model.version, 'provider_id': str(model.provider_id), 'provider_name': model.provider.name,
            'offering_id': str(route.offering_id) if route else selection.get('offering_id'),
            'offering_name': route.offering.name if route else None,
            'access_route_id': str(route.pk) if route else None,
            'access_route_name': route.name if route else None,
            'subscription_plan_id': str(resolved['plan'].pk) if resolved.get('plan') else None,
            'subscription_plan': ({'id': str(resolved['plan'].pk), 'name': resolved['plan'].name,
                'period': resolved['plan'].period,
                'included_quantity': str(resolved['plan'].included_quantity) if resolved['plan'].included_quantity is not None else None,
                'included_unit': resolved['plan'].included_unit or None,
                'allowance_numeric': resolved['plan'].included_quantity is not None}
                if resolved.get('plan') else None)}
        return selection, catalogue, pricing, reason
    raise ValueError('Selected catalogue entity type is invalid.')


def resolve_talking_flyer_item_costs(requirements: TalkingFlyerProductionRequirements, *, at: datetime,
                                     owner=None, project=None) -> list[ResolvedFlyerItem]:
    """Resolve persisted asset, voice and audio identities to authoritative price evidence."""
    if not isinstance(requirements, TalkingFlyerProductionRequirements) or not requirements.pk:
        raise ValueError('A saved Talking Flyer requirements record is required for item resolution.')
    if owner is not None and requirements.owner_id not in (None, owner.pk):
        raise ValueError('Talking Flyer requirements belong to another user.')
    if project is not None and requirements.project_id not in (None, project.pk):
        raise ValueError('Talking Flyer requirements belong to another project.')

    items = []
    source_rows = []
    for row in requirements.assets.select_related('character', 'variation_of').prefetch_related('scenes').order_by('pk'):
        scenes = list(row.scenes.order_by('pk'))
        source_rows.append(('asset', row, 'assets', 'image_visual_assets', 'visual_assets', {
            'shared': row.shared, 'variation_of': str(row.variation_of_id) if row.variation_of_id else None,
            'character_id': str(row.character_id) if row.character_id else None,
            'exists_already': row.exists_already,
            'scene_ids': [str(scene.pk) for scene in scenes],
            'scene_details': [{'id': str(scene.pk), 'name': scene.name} for scene in scenes]}))
    for row in requirements.voices.order_by('pk'):
        voice_activity = {'voice-conversion': 'voice_replacement',
                          'new-text-to-speech': 'voice_narration'}.get(row.method, 'voice_narration')
        source_rows.append(('voice', row, 'voices', 'voice_audio_production', voice_activity, {}))
    for row in requirements.audio_requirements.prefetch_related('scenes').order_by('pk'):
        activity = {'music': 'music', 'background-music': 'music', 'sound-effect': 'sound_effects',
                    'sound_effect': 'sound_effects'}.get(row.kind, 'music')
        source_rows.append(('audio', row, 'audio', 'voice_audio_production', activity,
            {'scene_ids': sorted(str(scene.pk) for scene in row.scenes.all()),
             'duration_seconds': str(row.duration_seconds) if row.duration_seconds is not None else None}))

    selections = requirements.catalogue_selections if isinstance(requirements.catalogue_selections, dict) else {}
    for item_type, row, key_prefix, stage, activity, relationships in source_rows:
        key = f'{key_prefix}:{row.pk}'
        selection, catalogue, pricing, reason = _selection_and_catalogue(requirements, key, stage, activity, at)
        assumptions = (selection or {}).get('assumptions', {})
        if not isinstance(assumptions, dict):
            raise ValueError(f'{key} assumptions must be an object.')
        allowed = {'quantity', 'billable_quantity', 'billing_unit', 'quantity_source', 'sourcing_method',
                   'formula_quantities', 'total_variations', 'attempt_source', 'planned_attempts',
                   'actual_attempts', 'successful_attempts', 'failed_attempts', 'allowance',
                   'requested_configuration', 'formula_quantities_source'}
        if set(assumptions) - allowed:
            raise ValueError(f'{key} contains unsupported costing assumptions.')
        qty = _decimal(assumptions.get('quantity'), f'{key}.quantity')
        billable = _decimal(assumptions.get('billable_quantity'), f'{key}.billable_quantity')
        if assumptions.get('total_variations') is not None:
            _decimal(assumptions['total_variations'], f'{key}.total_variations')
        requested_configuration = assumptions.get('requested_configuration')
        if requested_configuration is not None and (
                not isinstance(requested_configuration, dict) or
                set(requested_configuration) - {'quality', 'resolution', 'aspect_ratio'} or
                any(not isinstance(value, str) or not value.strip() or len(value) > 40
                    for value in requested_configuration.values())):
            raise ValueError(f'{key}.requested_configuration is invalid.')
        sourcing_method = assumptions.get('sourcing_method')
        if sourcing_method is not None and sourcing_method not in (
            'existing_asset', 'stock', 'ai_generated', 'custom_design', 'manual', 'other',
        ):
            raise ValueError(f'{key}.sourcing_method is invalid.')
        formula_quantities = assumptions.get('formula_quantities')
        if formula_quantities is not None:
            if not isinstance(formula_quantities, dict):
                raise ValueError(f'{key}.formula_quantities must be an object.')
            formula_quantities = {
                name: str(_decimal(value, f'{key}.formula_quantities.{name}'))
                for name, value in formula_quantities.items()
                if isinstance(name, str)
            }
        formula_quantities_source = assumptions.get('formula_quantities_source')
        if formula_quantities_source not in (None, 'user_estimate'):
            raise ValueError(f'{key}.formula_quantities_source is invalid.')
        if formula_quantities and formula_quantities_source != 'user_estimate':
            raise ValueError(f'{key} formula quantities supplied by the client must be labeled user_estimate.')
        billing_unit = assumptions.get('billing_unit')
        source = assumptions.get('quantity_source', 'not_supplied' if qty is None else 'user_estimate')
        if source not in ('user_estimate', 'provider_reported_actual', 'calculated_from_validated_inputs',
                          'derived_pricing_rule', 'not_supplied'):
            raise ValueError(f'{key}.quantity_source is invalid.')
        if source not in ('user_estimate', 'not_supplied'):
            raise ValueError(f'{key} source values other than user_estimate are server controlled.')
        if qty is not None and source != 'user_estimate':
            raise ValueError(f'{key} quantities supplied by the client must be labeled user_estimate.')
        attempt_data = _attempts(selection or {}, assumptions)
        attempt_source = assumptions.get('attempt_source', 'user_estimate' if any(value is not None for value in attempt_data.values()) else None)
        if attempt_source not in (None, 'user_estimate'):
            raise ValueError(f'{key} client-supplied attempts must be labeled user_estimate.')
        allowance = assumptions.get('allowance')
        normalized_allowance = None
        if allowance is not None:
            if not isinstance(allowance, dict) or set(allowance) - {'included_quantity', 'unit', 'remaining_quantity', 'source', 'period'}:
                raise ValueError(f'{key}.allowance is invalid.')
            included = _decimal(allowance.get('included_quantity'), f'{key}.allowance.included_quantity')
            remaining = _decimal(allowance.get('remaining_quantity'), f'{key}.allowance.remaining_quantity')
            if included is not None and remaining is not None and Decimal(remaining) > Decimal(included):
                raise ValueError(f'{key} remaining allowance cannot exceed its included quantity.')
            unit = allowance.get('unit')
            if not isinstance(unit, str) or not unit.strip():
                raise ValueError(f'{key}.allowance.unit is required.')
            if allowance.get('source') not in ('user_estimate', 'provider_reported_actual',
                    'configured_plan', 'derived_pricing_rule'):
                raise ValueError(f'{key}.allowance.source is invalid.')
            if allowance.get('source') != 'user_estimate':
                raise ValueError(f'{key} client-supplied allowance must be labeled user_estimate.')
            if unit and billing_unit and unit != billing_unit:
                raise ValueError(f'{key} allowance unit must match the billing unit.')
            normalized_allowance = {'included_quantity': included, 'unit': unit,
                'remaining_quantity': remaining, 'source': allowance.get('source'),
                'period': allowance.get('period')}
        expected_unit = pricing.get('unit') if pricing else None
        if pricing and pricing.get('method') == ModelPricing.Method.FORMULA:
            formula_units = {part.get('unit') for part in (pricing.get('formula_spec') or {}).get('components', [])}
            if billing_unit and billing_unit not in formula_units:
                raise ValueError(f'{key} billing unit does not match a unit in the selected formula price.')
        elif billing_unit and expected_unit and billing_unit != expected_unit:
            raise ValueError(f'{key} billing unit does not match the selected pricing record.')
        if normalized_allowance and normalized_allowance['unit'] and expected_unit and expected_unit != 'formula' and normalized_allowance['unit'] != expected_unit:
            raise ValueError(f'{key} allowance unit does not match the selected pricing record.')
        if normalized_allowance and expected_unit == 'formula' and normalized_allowance['unit'] not in formula_units:
            raise ValueError(f'{key} allowance unit does not match a unit in the selected formula price.')
        incomplete = reason
        formula_estimate_supplied = (
            pricing is not None and pricing.get('method') == ModelPricing.Method.FORMULA and
            bool(formula_quantities)
        )
        if not incomplete and selection and qty is None and not formula_estimate_supplied:
            incomplete = 'Quantity is not supplied; no billing quantity has been inferred.'
        if pricing and pricing.get('method') == ModelPricing.Method.FORMULA:
            if item_type == 'asset':
                supplied_formula_quantities = formula_quantities or {}
                formula_quantities = {}
                unresolved = set()
                image_quantity_keys = {'image_count', 'images', 'generation_requests', 'image_output_count'}
                for component in (pricing.get('formula_spec') or {}).get('components', []):
                    quantity_key = component['quantity_key']
                    if quantity_key in image_quantity_keys and billable is not None:
                        formula_quantities[quantity_key] = billable
                    elif quantity_key in supplied_formula_quantities:
                        formula_quantities[quantity_key] = supplied_formula_quantities[quantity_key]
                    elif component.get('optional'):
                        formula_quantities[quantity_key] = '0'
                    else:
                        unresolved.add(quantity_key)
                if unresolved:
                    incomplete = incomplete or (
                        'Provider formula requires usage quantities that cannot be derived from the requested image count: '
                        + ', '.join(sorted(unresolved)) + '.')
            elif not isinstance(formula_quantities, dict) or not formula_quantities:
                incomplete = incomplete or 'Formula quantity inputs are not supplied.'
        if selection and selection.get('entity_type') == 'tool' and attempt_data['failed_attempts'] is not None:
            incomplete = incomplete or 'Tool pricing has no configured failed-attempt billing policy.'
        if pricing and pricing.get('method') != ModelPricing.Method.FORMULA and attempt_data['failed_attempts'] is not None and pricing.get('failed_attempt_billing') is None:
            incomplete = incomplete or 'The selected model price does not define failed-attempt billing.'
        if normalized_allowance and normalized_allowance['included_quantity'] is None:
            incomplete = incomplete or 'No numeric included allowance is configured; usage is not treated as unlimited.'
        if catalogue and catalogue.get('subscription_plan') and not catalogue['subscription_plan']['allowance_numeric']:
            incomplete = incomplete or 'The selected subscription plan has no numeric allowance; usage is not treated as unlimited.'
        if pricing and pricing.get('method') == 'monthly_subscription' and pricing.get('subscription_plan') and not pricing['subscription_plan']['allowance_numeric']:
            incomplete = incomplete or 'The selected tool subscription plan has no numeric allowance; usage is not treated as unlimited.'
        if selection and selection.get('entity_type') == 'tool' and any(value is not None for value in attempt_data.values()):
            incomplete = incomplete or 'Tool pricing does not define model-style attempt accounting.'
        if pricing and pricing.get('method') != ModelPricing.Method.FORMULA and attempt_data['failed_attempts'] is not None and pricing.get('failed_attempt_billing') == 'unknown':
            incomplete = incomplete or 'The selected model price has an unknown failed-attempt billing policy.'
        items.append({'calculator': 'talking_flyer', 'workflow': 'talking_flyer',
            'requirements_id': str(requirements.pk), 'item_type': item_type, 'item_id': str(row.pk),
            'item_name': row.name or {'asset': 'Visual asset', 'voice': 'Voice requirement', 'audio': 'Audio requirement'}[item_type],
            'stage_id': stage, 'operation': activity, 'relationships': relationships,
            'catalogue_selection': selection, 'resolved_catalogue': catalogue, 'pricing': pricing,
            'assumptions': {'quantity': qty, 'billable_quantity': billable,
                'billing_unit': billing_unit or (None if expected_unit == 'formula' else expected_unit),
                'quantity_source': source, **attempt_data, 'attempt_source': attempt_source, 'allowance': normalized_allowance,
                'sourcing_method': sourcing_method,
                'formula_quantities': formula_quantities,
                'formula_quantities_source': formula_quantities_source,
                'total_variations': assumptions.get('total_variations'),
                'requested_configuration': requested_configuration,
                'attempt_billing_supported': selection is None or selection.get('entity_type') == 'model'},
            'resolution_status': 'not_selected' if selection is None else ('incomplete' if incomplete else 'resolved'),
            'incomplete_reason': incomplete if selection is not None else reason})
    # Detect orphaned/stale or foreign item keys instead of silently dropping selections.
    known = {f'{prefix}:{row.pk}' for _, row, prefix, *_ in source_rows}
    if set(selections) - known:
        raise ValueError('A catalogue selection references an item outside this production requirements record.')
    return items
