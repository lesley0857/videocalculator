"""Database-backed pricing lookup and orchestration around the pure cost engine."""
import json
import re
from datetime import datetime
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.pricing.engines.production_cost import ProductionCostEngine, decimal_value
from apps.pricing.formulae import calculate_formula, formula_quantity_keys
from apps.pricing.contracts import validate_talking_flyer_contract, validate_video_generation_contract
from apps.pricing.models import (CostEstimate, CreditPackage, ExchangeRate, ModelPricing, OperationPricing,
    ProductionOverheadPricing, ProductionTool, ProductionToolPricing, SubscriptionPlan)
from apps.pricing.production_workflow import (
    STAGE_IDS, default_stage_for_activities, validate_contingency,
    validate_production_stages,
)
from apps.video_registry.models import AccessRoute, Capability, Provider, ProviderOffering, Specialty, VideoModel, Workflow
from apps.video_registry.services import capability_is_verified, validate_catalogue_selection, validate_model_configuration

ESTIMATE_INPUT_SEMANTICS = (
    'Calculation inputs are user-supplied costing assumptions; optional attempt counts are not provider-observed usage.'
)


def parse_datetime(value, name='as_of'):
    if value in (None, ''):
        return timezone.now()
    if not isinstance(value, str):
        raise ValueError(f'{name} must be an ISO-8601 timestamp.')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        raise ValueError(f'{name} must be an ISO-8601 timestamp.')
    if timezone.is_naive(parsed):
        raise ValueError(f'{name} must include a timezone.')
    return parsed


def _effective(queryset, at):
    return queryset.filter(is_active=True, effective_from__lte=at).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=at))


def _exact_amount(value):
    if not value:
        return '0'
    amount = format(value, 'f')
    return amount.rstrip('0').rstrip('.') if '.' in amount else amount


def get_model_pricing_records(*, video_model_id=None, workflow_slug=None, access_route_id=None, at=None):
    at = at or timezone.now()
    queryset = _effective(ModelPricing.objects.select_related('video_model__provider', 'workflow'), at)
    if video_model_id:
        try:
            video_model_id = UUID(str(video_model_id))
        except (TypeError, ValueError):
            raise ValueError('video_model_id must be a registered model UUID.')
        queryset = queryset.filter(video_model_id=video_model_id)
    if access_route_id:
        try:
            access_route_id = UUID(str(access_route_id))
        except (TypeError, ValueError):
            raise ValueError('access_route must be a registered route UUID.')
        queryset = queryset.filter(access_route_id=access_route_id)
    if workflow_slug:
        if not Workflow.objects.filter(slug=workflow_slug, is_active=True).exists():
            raise ValueError('Unknown workflow filter.')
        queryset = queryset.filter(Q(workflow__slug=workflow_slug) | Q(workflow__isnull=True))
    return list(queryset.order_by('video_model__provider__name', 'video_model__name', 'video_model__version', 'workflow__slug', 'method'))


def get_model_pricing_for_version(video_model: VideoModel, workflow: Workflow | None, at: datetime, record_id=None, configuration=None, access_route=None):
    configuration = configuration or {}
    queryset = _effective(ModelPricing.objects.filter(video_model=video_model).select_related('workflow'), at)
    queryset = queryset.filter(access_route=access_route) if access_route else queryset.filter(access_route__isnull=True)
    if record_id:
        try:
            record = queryset.get(pk=record_id)
        except (ModelPricing.DoesNotExist, ValidationError, ValueError):
            raise ValueError('Selected pricing record is unavailable for this model version and date.')
        if record.workflow_id not in (None, workflow.pk if workflow else None) or record.configuration != configuration or record.access_route_id != (access_route.pk if access_route else None):
            raise ValueError('Selected pricing record does not apply to this workflow, configuration, or access route.')
        return record
    if workflow:
        exact = list(queryset.filter(workflow=workflow, configuration=configuration))
        if len(exact) > 1:
            raise ValueError('Multiple active pricing methods apply; select pricing_record_id explicitly.')
        if exact:
            return exact[0]
    generic = list(queryset.filter(workflow__isnull=True, configuration=configuration))
    if len(generic) > 1:
        raise ValueError('Multiple active pricing methods apply; select pricing_record_id explicitly.')
    return generic[0] if generic else None


def get_exchange_rates(*, at=None):
    at = at or timezone.now()
    rows = ExchangeRate.objects.filter(effective_at__lte=at).order_by('base_currency', 'quote_currency', '-effective_at')
    latest = {}
    for row in rows:
        latest.setdefault((row.base_currency, row.quote_currency), row)
    return list(latest.values())


def _evidence(record):
    return [{
        'source_url': record.source_url,
        'description': record.evidence_description,
        'checked_at': record.checked_at.isoformat() if record.checked_at else None,
        'verification_status': record.verification_status,
    }]


def serialize_model_pricing(record):
    return {
        'id': str(record.pk), 'video_model_id': str(record.video_model_id),
        'provider': record.video_model.provider.name, 'model': record.video_model.name,
        'version': record.video_model.version, 'workflow': record.workflow.slug if record.workflow else None,
        'model_family': record.video_model.family or None,
        'offering': {'id': str(record.access_route.offering_id), 'name': record.access_route.offering.name} if record.access_route_id else None,
        'access_route': {'id': str(record.access_route_id), 'name': record.access_route.name,
            'route_type': record.access_route.route_type} if record.access_route_id else None,
        'method': record.method, 'rate': str(record.rate) if record.rate is not None else None, 'unit': record.unit, 'currency': record.currency,
        'formula_spec': record.formula_spec,
        'configuration': record.configuration,
        'minimum_billable_seconds': str(record.minimum_billable_seconds) if record.minimum_billable_seconds is not None else None,
        'billing_increment_seconds': str(record.billing_increment_seconds) if record.billing_increment_seconds is not None else None,
        'failed_attempt_billing': record.failed_attempt_billing,
        'effective_from': record.effective_from.isoformat(), 'effective_until': record.effective_until.isoformat() if record.effective_until else None,
        'record_kind': record.record_kind, 'promotion_label': record.promotion_label,
        'verification_status': record.verification_status, 'evidence': _evidence(record),
    }


def serialize_exchange_rate(record):
    return {'id': str(record.pk), 'base_currency': record.base_currency, 'quote_currency': record.quote_currency,
            'rate': str(record.rate), 'effective_at': record.effective_at.isoformat(), 'source': record.source,
            'verification_status': record.verification_status}


def _package_snapshot(record):
    return {'id': str(record.pk), 'name': record.name, 'credit_quantity': str(record.credit_quantity), 'price': str(record.price), 'currency': record.currency,
            'record_kind': record.record_kind, 'promotion_label': record.promotion_label,
            'effective_from': record.effective_from.isoformat(), 'effective_until': record.effective_until.isoformat() if record.effective_until else None,
            'verification_status': record.verification_status, 'evidence': _evidence(record)}


def _plan_snapshot(record):
    return {'id': str(record.pk), 'provider_id': str(record.provider_id),
            'provider_offering_id': str(record.provider_offering_id) if record.provider_offering_id else None,
            'name': record.name, 'slug': record.slug, 'period': record.period, 'period_days': record.period_days,
            'subscription_price': str(record.subscription_price), 'currency': record.currency,
            'terms': record.terms, 'record_kind': record.record_kind, 'promotion_label': record.promotion_label,
            'included_credits': str(record.included_credits) if record.included_credits is not None else None,
            'included_quantity': str(record.included_quantity) if record.included_quantity is not None else None,
            'included_unit': record.included_unit, 'allocation_method': record.allocation_method,
            'expected_monthly_projects': record.expected_monthly_projects,
            'expected_monthly_hours': str(record.expected_monthly_hours) if record.expected_monthly_hours is not None else None,
            'additional_credit_quantity': str(record.additional_credit_quantity) if record.additional_credit_quantity is not None else None,
            'additional_credit_price': str(record.additional_credit_price) if record.additional_credit_price is not None else None,
            'verification_status': record.verification_status, 'effective_from': record.effective_from.isoformat(),
            'effective_until': record.effective_until.isoformat() if record.effective_until else None}


def _pricing_snapshot(record):
    result = serialize_model_pricing(record)
    return {key: result[key] for key in (
        'id', 'method', 'rate', 'unit', 'currency', 'minimum_billable_seconds',
        'billing_increment_seconds', 'failed_attempt_billing', 'configuration', 'formula_spec', 'offering', 'access_route', 'record_kind', 'promotion_label', 'verification_status', 'evidence')}


def _tool_price_snapshot(record):
    return {'id': str(record.pk), 'name': record.name, 'cost_type': record.cost_type, 'method': record.method,
        'rate': str(record.rate), 'currency': record.currency, 'unit': record.unit,
        'subscription_plan_id': str(record.subscription_plan_id) if record.subscription_plan_id else None,
        'subscription_plan': ({'id': str(record.subscription_plan_id), 'name': record.subscription_plan.name,
            'period': record.subscription_plan.period, 'subscription_price': str(record.subscription_plan.subscription_price),
            'currency': record.subscription_plan.currency,
            'included_quantity': str(record.subscription_plan.included_quantity) if record.subscription_plan.included_quantity is not None else None,
            'included_unit': record.subscription_plan.included_unit or None,
            'allowance_numeric': record.subscription_plan.included_quantity is not None,
            'allocation_method': record.subscription_plan.allocation_method or None}
            if record.subscription_plan_id else None),
        'included_quantity': str(record.included_quantity) if record.included_quantity is not None else None,
        'allocation_method': record.allocation_method, 'expected_monthly_projects': record.expected_monthly_projects,
        'expected_monthly_hours': str(record.expected_monthly_hours) if record.expected_monthly_hours is not None else None,
        'verification_status': record.verification_status, 'evidence': _evidence(record),
        'effective_from': record.effective_from.isoformat(),
        'effective_until': record.effective_until.isoformat() if record.effective_until else None}


def _canonical_plan_tool_snapshot(plan, allocation_record=None):
    period_days = 365 if plan.period == SubscriptionPlan.Period.ANNUAL else (plan.period_days if plan.period == SubscriptionPlan.Period.CUSTOM else 30)
    monthly_rate = Decimal(plan.subscription_price)
    if plan.period == SubscriptionPlan.Period.ANNUAL:
        monthly_rate /= Decimal('12')
    elif plan.period == SubscriptionPlan.Period.CUSTOM:
        monthly_rate *= Decimal('30') / Decimal(period_days)
    evidence = _evidence(plan)
    if allocation_record:
        evidence += _evidence(allocation_record)
    return {'id': str(plan.pk), 'subscription_plan_id': str(plan.pk), 'name': plan.name,
        'cost_type': ProductionToolPricing.CostType.SUBSCRIPTION,
        'method': ProductionToolPricing.Method.MONTHLY_SUBSCRIPTION,
        'rate': str(monthly_rate), 'monthly_rate': str(monthly_rate), 'cash_price': str(plan.subscription_price),
        'period': plan.period, 'period_days': period_days, 'currency': plan.currency,
        'unit': 'month', 'allocation_method': plan.allocation_method or (allocation_record.allocation_method if allocation_record else ''),
        'expected_monthly_projects': plan.expected_monthly_projects or (allocation_record.expected_monthly_projects if allocation_record else None),
        'expected_monthly_hours': str(plan.expected_monthly_hours or (allocation_record.expected_monthly_hours if allocation_record else '')) or None,
        'included_quantity': str(plan.included_quantity) if plan.included_quantity is not None else None,
        'included_credits': str(plan.included_credits) if plan.included_credits is not None else None,
        'included_unit': plan.included_unit, 'terms': plan.terms,
        'record_kind': plan.record_kind, 'promotion_label': plan.promotion_label,
        'verification_status': plan.verification_status,
        'evidence': evidence, 'effective_from': plan.effective_from.isoformat(),
        'effective_until': plan.effective_until.isoformat() if plan.effective_until else None,
        'offering_id': str(plan.provider_offering_id) if plan.provider_offering_id else None}


def _has_manual_stage_estimate(raw_inputs, stage_id, provider_name):
    """Require an explicit provider/product assumption for otherwise unpriced work."""
    for stage in raw_inputs.get('production_stages') or []:
        if not isinstance(stage, dict) or stage.get('stage_id') != stage_id:
            continue
        for expense in stage.get('expenses') or []:
            if not isinstance(expense, dict):
                continue
            provider = expense.get('provider')
            product = expense.get('product')
            assumption = expense.get('pricing_assumption')
            if (isinstance(provider, str) and provider.strip() == provider_name and
                    isinstance(product, str) and product.strip() and isinstance(assumption, str) and assumption.strip()
                    and expense.get('amount') not in (None, '')):
                return True
    return False


def _overhead_price_snapshot(record):
    return {'id': str(record.pk), 'name': record.name, 'category': record.category, 'method': record.method,
        'rate': str(record.rate), 'currency': record.currency, 'unit': record.unit,
        'expected_monthly_projects': record.expected_monthly_projects,
        'expected_monthly_hours': str(record.expected_monthly_hours) if record.expected_monthly_hours is not None else None,
        'verification_status': record.verification_status, 'evidence': _evidence(record)}


def _select_operation_pricing(operation_key, provider_id, at, record_id=None):
    queryset = _effective(OperationPricing.objects.filter(operation_key=operation_key), at).select_related('provider')
    if record_id:
        try:
            record = queryset.get(pk=record_id)
        except (OperationPricing.DoesNotExist, ValueError):
            raise ValueError('Selected operation pricing is unavailable.')
        if record.provider_id not in (None, provider_id):
            raise ValueError('Selected operation pricing is for a different provider.')
        return record
    if provider_id:
        record = queryset.filter(provider_id=provider_id).first()
        if record:
            return record
    return queryset.filter(provider__isnull=True).first()


def _operation_snapshot(record):
    return {'id': str(record.pk), 'operation_key': record.operation_key, 'label': record.label, 'method': record.method,
            'rate': str(record.rate), 'unit': record.unit, 'currency': record.currency,
            'record_kind': record.record_kind, 'promotion_label': record.promotion_label,
            'failed_attempt_billing': record.failed_attempt_billing, 'verification_status': record.verification_status,
            'evidence': _evidence(record)}


def _video_capability(model, workflow, predicate):
    rows = Capability.objects.filter(model=model, is_active=True).filter(Q(workflow=workflow) | Q(workflow__isnull=True))
    matches = [row for row in rows if predicate(row.key.lower())]
    exact = next((row for row in matches if workflow and row.workflow_id == workflow.pk), None)
    return exact or next((row for row in matches if row.workflow_id is None), None)


def _check_video_requirements(model, workflow, project, scenes):
    """Reject verified conflicts and return warnings for requirements the catalogue cannot verify."""
    warnings = []
    requirements = [
        ('aspect ratio', project.get('aspect_ratio'), lambda key: 'aspect' in key and 'ratio' in key),
        ('resolution', project.get('output_resolution'), lambda key: 'resolution' in key),
    ]
    for label, requested, matches in requirements:
        if not requested:
            continue
        capability = _video_capability(model, workflow, matches)
        if capability is None:
            warnings.append(f'{model.name}: {label} support is not recorded for this workflow; compatibility is unverified.')
        elif capability.status == Capability.Status.NOT_SUPPORTED:
            raise ValueError(f'{model.name} does not support the requested {label}.')
        elif capability.status != Capability.Status.SUPPORTED or not capability_is_verified(capability):
            warnings.append(f'{model.name}: {label} capability is {capability.status} or lacks current verification; compatibility is unverified.')
        else:
            values = capability.allowed_values or ([item.strip() for item in capability.value.split(',') if item.strip()] if capability.value else [])
            if values and str(requested) not in {str(item) for item in values}:
                raise ValueError(f'{model.name} does not support the requested {label} value {requested}.')
            if not values:
                warnings.append(f'{model.name}: the verified {label} capability has no selectable values; exact compatibility is unverified.')

    references = [scene for scene in scenes if scene.get('reference_image_url')]
    if references:
        capability = _video_capability(model, workflow, lambda key: ('reference' in key and 'image' in key) or 'image_to_video' in key)
        if capability is None or capability.status != Capability.Status.SUPPORTED or not capability_is_verified(capability):
            if capability and capability.status == Capability.Status.NOT_SUPPORTED:
                raise ValueError(f'{model.name} does not support reference images for the selected workflow.')
            warnings.append(f'{model.name}: reference-image support is not verified for this workflow.')

    if project.get('audio_approach') == 'native_model':
        capability = _video_capability(model, workflow, lambda key: 'native_audio' in key)
        if capability and capability.status == Capability.Status.NOT_SUPPORTED:
            raise ValueError(f'{model.name} does not support native generated audio.')
        if capability is None or capability.status != Capability.Status.SUPPORTED or not capability_is_verified(capability):
            warnings.append(f'{model.name}: native audio support is not verified; separate audio services are not assumed.')

    duration_cap = _video_capability(model, workflow, lambda key: 'duration' in key and ('max' in key or 'maximum' in key))
    if duration_cap is None or duration_cap.status != Capability.Status.SUPPORTED or not capability_is_verified(duration_cap):
        warnings.append(f'{model.name}: maximum generated scene duration is not verified; compatibility with scene lengths is unconfirmed.')
    else:
        maximum = duration_cap.maximum_value
        if maximum is None and duration_cap.value:
            try:
                maximum = Decimal(duration_cap.value)
            except Exception:
                maximum = None
        if maximum is None:
            warnings.append(f'{model.name}: verified duration capability has no numeric maximum; scene-length compatibility is unconfirmed.')
        else:
            if 'minute' in duration_cap.unit.lower():
                maximum *= Decimal('60')
            too_long = [scene for scene in scenes if Decimal(scene['expected_generated_duration_seconds'] or scene['planned_duration_seconds']) > maximum]
            if too_long:
                raise ValueError(f'{model.name} maximum verified generation duration is {maximum} seconds; assigned scene(s) exceed it.')
    return warnings


def prepare_estimate_inputs(raw_inputs: dict, *, talking_flyer_requirements=None, requirements_owner=None) -> dict:
    if not isinstance(raw_inputs, dict):
        raise ValueError('Request body must be a JSON object.')
    forbidden = {'rate', 'price', 'unit_price', 'currency_rate', 'exchange_rate', 'exchange_rates', 'max_exchange_rate_age_days', 'resolved_snapshot'} & set(raw_inputs)
    if forbidden:
        raise ValueError('Prices and exchange rates must come from the authoritative pricing registry.')
    at = parse_datetime(raw_inputs.get('as_of'))
    calculator_type = raw_inputs.get('calculator_type', CostEstimate.CalculatorType.GENERAL)
    if calculator_type not in CostEstimate.CalculatorType.values:
        raise ValueError('calculator_type must be talking_flyer, video_generation, or general.')
    raw_tools_for_contract = raw_inputs.get('tools', [])
    if not isinstance(raw_tools_for_contract, list):
        raise ValueError('tools must be a list.')
    talking_flyer = None
    video_generation = None
    if calculator_type == CostEstimate.CalculatorType.TALKING_FLYER:
        talking_flyer = validate_talking_flyer_contract(raw_inputs.get('talking_flyer'))
    elif calculator_type == CostEstimate.CalculatorType.VIDEO_GENERATION:
        video_generation = validate_video_generation_contract(raw_inputs.get('video_generation'), raw_tools_for_contract)
    elif raw_inputs.get('talking_flyer') is not None or raw_inputs.get('video_generation') is not None:
        raise ValueError('Calculator-specific contracts require their matching calculator_type.')
    output_currency = raw_inputs.get('output_currency', 'USD')
    if not isinstance(output_currency, str) or len(output_currency) != 3 or not output_currency.isalpha() or output_currency != output_currency.upper():
        raise ValueError('output_currency must be a three-letter uppercase currency code.')
    raw_components = raw_inputs.get('components', [])
    if not isinstance(raw_components, list):
        raise ValueError('components must be a list.')
    if not raw_components and raw_inputs.get('production_stages') is None:
        raise ValueError('At least one component or production stage is required.')
    if len(raw_components) > 100:
        raise ValueError('A maximum of 100 model components is allowed.')
    clip_assignments = {}
    if talking_flyer and raw_components:
        clips = talking_flyer['clip_plan']['clips']
        video_component_indices = [index for index, raw in enumerate(raw_components)
                                   if isinstance(raw, dict) and not raw.get('scriptwriting_component')]
        for component_index, raw in enumerate(raw_components):
            if not isinstance(raw, dict):
                raise ValueError(f'components[{component_index}] must be an object.')
            if raw.get('scriptwriting_component'):
                if (raw.get('stage_id') != 'script_creative_development' or
                        raw.get('specialty_slug') != 'scriptwriting-creative-development' or
                        raw.get('script_cost_section') not in ('historical_initial', 'historical_revisions', 'future_refinement')):
                    raise ValueError(f'components[{component_index}] contains an invalid Script & Creative costing role.')
                continue
            assigned = raw.get('clip_sequences')
            if assigned is None:
                if len(video_component_indices) != 1:
                    raise ValueError('Each Talking Flyer model component must specify clip_sequences when multiple components are selected.')
                assigned = [clip['sequence'] for clip in clips]
            if not isinstance(assigned, list) or not assigned:
                raise ValueError(f'components[{component_index}].clip_sequences must be a non-empty list.')
            for sequence in assigned:
                if isinstance(sequence, bool) or not isinstance(sequence, int):
                    raise ValueError(f'components[{component_index}].clip_sequences must contain integer sequence numbers.')
                if sequence in clip_assignments:
                    raise ValueError('Each planned clip must be assigned to exactly one model component.')
                clip_assignments[sequence] = component_index
        if video_component_indices and set(clip_assignments) != {clip['sequence'] for clip in clips}:
            raise ValueError('Every planned clip must be assigned to a model component.')
    scene_assignments = {}
    if video_generation:
        ai_scenes = [scene for scene in video_generation['scenes'] if scene['generation_method'] == 'ai_video']
        for component_index, raw in enumerate(raw_components):
            assigned = raw.get('scene_sequences')
            if assigned is None:
                if len(raw_components) != 1:
                    raise ValueError('Each Video Generation model component must specify scene_sequences when multiple models are selected.')
                assigned = [scene['sequence'] for scene in ai_scenes]
            if not isinstance(assigned, list) or not assigned:
                raise ValueError(f'components[{component_index}].scene_sequences must be a non-empty list of AI-generated scenes.')
            for sequence in assigned:
                if isinstance(sequence, bool) or not isinstance(sequence, int):
                    raise ValueError(f'components[{component_index}].scene_sequences must contain integer scene numbers.')
                if sequence in scene_assignments:
                    raise ValueError('Each AI-generated scene must be assigned to exactly one model component.')
                scene_assignments[sequence] = component_index
        if set(scene_assignments) != {scene['sequence'] for scene in ai_scenes}:
            raise ValueError('Every AI-generated scene must be assigned to a model component. Existing-asset and manual scenes are not billable AI generations.')
    components = []
    compatibility_warnings = []
    component_subscription_plan_ids = set()
    component_subscription_plan_owners = {}
    for index, raw in enumerate(raw_components):
        if not isinstance(raw, dict):
            raise ValueError(f'components[{index}] must be an object.')
        if {'rate', 'price', 'currency', 'unit_rate', 'pricing'} & set(raw):
            raise ValueError(f'components[{index}] cannot contain client-supplied prices.')
        script_component = bool(raw.get('scriptwriting_component'))
        if script_component and (not talking_flyer or raw.get('stage_id') != 'script_creative_development' or
                raw.get('specialty_slug') != 'scriptwriting-creative-development'):
            raise ValueError(f'components[{index}] contains an invalid Script & Creative model selection.')
        script_usage_basis = 'catalogue_generation_price'
        if script_component:
            rounds = raw.get('script_revision_count', 1)
            if isinstance(rounds, bool) or not isinstance(rounds, int) or not 1 <= rounds <= 100:
                raise ValueError(f'components[{index}].script_revision_count must be a positive whole number no greater than 100.')
        try:
            model = VideoModel.objects.select_related('provider').get(pk=raw.get('video_model_id'))
        except (VideoModel.DoesNotExist, ValueError, ValidationError):
            raise ValueError(f'components[{index}] references an unknown model version.')
        if calculator_type != CostEstimate.CalculatorType.GENERAL and (model.status != VideoModel.Status.ACTIVE or model.provider.status != Provider.Status.ACTIVE):
            raise ValueError(f'components[{index}] references an inactive provider or model version.')
        workflow = None
        if raw.get('workflow_slug'):
            try:
                workflow = Workflow.objects.get(slug=raw['workflow_slug'], is_active=True)
            except Workflow.DoesNotExist:
                raise ValueError(f'components[{index}] references an unknown workflow.')
            if not model.workflows.filter(pk=workflow.pk).exists():
                raise ValueError(f'Workflow {workflow.slug} is not supported by the selected model version.')
        configuration = raw.get('configuration') or {}
        try:
            configuration = validate_model_configuration(model, workflow, configuration)
        except ValueError as exc:
            raise ValueError(f'components[{index}]: {exc}')
        selection = validate_catalogue_selection(specialty_slug=raw.get('specialty_slug'),
            provider_id=raw.get('provider_id'), offering_id=raw.get('offering_id'),
            plan_id=raw.get('subscription_plan_id'), route_id=raw.get('access_route_id'), model=model, at=at)
        access_route = selection.get('route')
        pricing_provider = access_route.offering.provider if access_route else model.provider
        duration = raw.get('duration_seconds')
        assigned_clips = [clip for clip in (talking_flyer['clip_plan']['clips'] if talking_flyer else []) if clip_assignments.get(clip['sequence']) == index]
        assigned_video_scenes = [scene for scene in (video_generation['scenes'] if video_generation else []) if scene_assignments.get(scene['sequence']) == index]
        if configuration.get('generation_duration_seconds'):
            configured_duration = decimal_value(configuration['generation_duration_seconds'], f'components[{index}].generation_duration_seconds', minimum=Decimal('0.001'))
            clip_durations = ([clip['duration_seconds'] for clip in talking_flyer['clip_plan']['clips'] if clip_assignments.get(clip['sequence']) == index] if talking_flyer else
                [scene['expected_generated_duration_seconds'] or scene['planned_duration_seconds'] for scene in video_generation['scenes'] if scene_assignments.get(scene['sequence']) == index] if video_generation else [raw.get('duration_seconds')])
            if any(duration is not None and decimal_value(duration, f'components[{index}].duration_seconds', minimum=Decimal('0.001')) > configured_duration for duration in clip_durations):
                raise ValueError(f'components[{index}] clip duration cannot exceed its configured generation duration.')
        pricing = get_model_pricing_for_version(model, workflow, at, raw.get('pricing_record_id'), configuration, access_route)
        snapshot = _pricing_snapshot(pricing) if pricing else None
        raw_quantities = (talking_flyer['script_usage_assumptions'].get(raw.get('script_cost_section'), {})
                          if script_component else raw.get('billing_quantities', {}))
        if not isinstance(raw_quantities, dict) or len(raw_quantities) > 32:
            raise ValueError(f'components[{index}].billing_quantities must be an object with at most 32 entries.')
        if any(not isinstance(key, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', key) for key in raw_quantities):
            raise ValueError(f'components[{index}].billing_quantities contains an invalid quantity key.')
        billing_quantities = {}
        for key, value in raw_quantities.items():
            billing_quantities[key] = str(decimal_value(value, f'components[{index}].billing_quantities.{key}', minimum=Decimal('0')))
        if pricing and pricing.method == ModelPricing.Method.FORMULA:
            allowed_quantity_keys = set(formula_quantity_keys(pricing.formula_spec))
            unknown_quantity_keys = set(billing_quantities) - allowed_quantity_keys
            if unknown_quantity_keys:
                raise ValueError(f'components[{index}] contains a quantity not used by its selected price: {sorted(unknown_quantity_keys)[0]}.')
            if script_component:
                ratio = Decimal(str(getattr(settings, 'TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD', '1.33')))
                if not ratio.is_finite() or ratio <= 0:
                    raise ValueError('TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD must be a positive decimal.')
                script_words = talking_flyer['word_count']
                section = raw['script_cost_section']
                rounds = int(raw.get('script_revision_count', 1))
                from apps.pricing.scriptwriting import (
                    estimate_context_word_count, estimated_text_token_quantity,
                )
                requirements_words = estimate_context_word_count(
                    getattr(talking_flyer_requirements, 'breakdown', {}) if talking_flyer_requirements else {})
                requested_changes_words = len(
                    talking_flyer['future_refinement_description'].split())
                input_words = script_words + requirements_words
                if section != 'historical_initial':
                    input_words += requested_changes_words
                input_tokens = int((Decimal(input_words) * ratio).to_integral_value(rounding=ROUND_CEILING))
                output_tokens = int((Decimal(script_words) * ratio).to_integral_value(rounding=ROUND_CEILING))
                formula_components = {
                    component['quantity_key']: component
                    for component in pricing.formula_spec['components']
                }
                auto_quantities = {}
                for key in allowed_quantity_keys:
                    quantity = estimated_text_token_quantity(
                        key, input_tokens=input_tokens, output_tokens=output_tokens)
                    if quantity is None:
                        continue
                    component = formula_components[key]
                    if section != 'historical_initial' and not component['per_attempt']:
                        quantity *= rounds
                    auto_quantities[key] = str(quantity)
                script_usage_basis = 'user_estimated_token_quantities' if any(
                    key in billing_quantities for key in auto_quantities) else 'text_based_token_estimate'
                for key, quantity in auto_quantities.items():
                    if key in allowed_quantity_keys and key not in billing_quantities:
                        billing_quantities[key] = quantity
            # The existing calculator assumptions provide these common quantities directly.
            if 'generation_requests' in allowed_quantity_keys:
                expected_requests = str(
                    raw.get('script_revision_count', 1) if script_component else raw.get('generation_requests', 1))
                if 'generation_requests' in billing_quantities and Decimal(billing_quantities['generation_requests']) != Decimal(expected_requests):
                    raise ValueError(f'components[{index}].billing_quantities.generation_requests must match the planned request count.')
                billing_quantities['generation_requests'] = expected_requests
            if not script_component and 'generated_seconds' in allowed_quantity_keys and duration is not None:
                exact_formula_durations = [Decimal(value) for value in (assigned_clips and [clip['duration_seconds'] for clip in assigned_clips] or
                    assigned_video_scenes and [scene['expected_generated_duration_seconds'] or scene['planned_duration_seconds'] for scene in assigned_video_scenes] or [])]
                per_request_seconds = (sum(exact_formula_durations, Decimal('0')) / Decimal(len(exact_formula_durations))
                    if exact_formula_durations else Decimal(str(duration)))
                if 'generated_seconds' in billing_quantities and Decimal(billing_quantities['generated_seconds']) != per_request_seconds:
                    raise ValueError(f'components[{index}].billing_quantities.generated_seconds must match the planned average duration per request.')
                billing_quantities['generated_seconds'] = str(per_request_seconds)
        elif billing_quantities:
            raise ValueError(f'components[{index}].billing_quantities is only accepted for a selected structured formula price.')
        provider_plans = _effective(SubscriptionPlan.objects.filter(provider=pricing_provider), at)
        plan = None
        if selection.get('plan'):
            try:
                plan_record = provider_plans.get(pk=selection['plan'].pk)
            except SubscriptionPlan.DoesNotExist:
                raise ValueError('Subscription plan does not belong to the selected model provider or is not effective.')
            plan_owner = component_subscription_plan_owners.get(plan_record.pk)
            if plan_record.pk in component_subscription_plan_ids and not (script_component and plan_owner == str(model.pk)):
                raise ValueError('The same subscription plan cannot be allocated to multiple model components in one estimate.')
            plan = _plan_snapshot(plan_record)
            component_subscription_plan_ids.add(plan_record.pk)
            component_subscription_plan_owners[plan_record.pk] = str(model.pk)
        packages = [_package_snapshot(item) for item in _effective(CreditPackage.objects.filter(provider=pricing_provider), at)]
        retry_allowance_total = None
        requests = raw.get('generation_requests', 1)
        if script_component and pricing and pricing.method in (
                ModelPricing.Method.FORMULA, ModelPricing.Method.FIXED_GENERATION,
                ModelPricing.Method.CREDITS_GENERATION):
            requests = raw.get('script_revision_count', 1)
        if isinstance(requests, bool):
            raise ValueError(f'components[{index}].generation_requests must be a positive whole number.')
        request_count = decimal_value(requests, f'components[{index}].generation_requests', minimum=Decimal('1'))
        if request_count != request_count.to_integral_value():
            raise ValueError(f'components[{index}].generation_requests must be a positive whole number.')
        request_count = int(request_count)
        clip_count = raw.get('clip_count', raw.get('generation_requests', 1))
        duration = raw.get('duration_seconds')
        if assigned_clips:
            exact_durations = [clip['duration_seconds'] for clip in assigned_clips]
            exact_count = len(exact_durations)
            average_duration = sum(map(Decimal, exact_durations), Decimal('0')) / exact_count
            if 'clip_count' in raw and int(clip_count) != exact_count:
                raise ValueError(f'components[{index}].clip_count must equal its assigned clip count.')
            if pricing and pricing.method not in (ModelPricing.Method.FIXED_GENERATION, ModelPricing.Method.CREDITS_GENERATION) and request_count != exact_count:
                raise ValueError(f'components[{index}].generation_requests must match assigned clips for duration-based pricing.')
            if duration is not None and decimal_value(duration, f'components[{index}].duration_seconds', minimum=Decimal('0.001')) != average_duration:
                raise ValueError(f'components[{index}].duration_seconds must match its assigned clips average; exact durations are preserved separately.')
            requests = int(request_count) if pricing and pricing.method in (ModelPricing.Method.FIXED_GENERATION, ModelPricing.Method.CREDITS_GENERATION) else exact_count
            clip_count = exact_count
            duration = str(average_duration)
        elif assigned_video_scenes:
            if workflow is None:
                raise ValueError(f'components[{index}] must select a registered workflow for its assigned Video Generation scenes.')
            compatibility_warnings.extend(_check_video_requirements(model, workflow, video_generation, assigned_video_scenes))
            exact_durations = [scene['expected_generated_duration_seconds'] or scene['planned_duration_seconds'] for scene in assigned_video_scenes]
            exact_count = len(exact_durations)
            average_duration = sum(map(Decimal, exact_durations), Decimal('0')) / exact_count
            if 'clip_count' in raw and int(clip_count) != exact_count:
                raise ValueError(f'components[{index}].clip_count must equal its assigned AI scene count.')
            if pricing and pricing.method not in (ModelPricing.Method.FIXED_GENERATION, ModelPricing.Method.CREDITS_GENERATION) and request_count != exact_count:
                raise ValueError(f'components[{index}].generation_requests must match assigned AI scenes for duration-based pricing.')
            if duration is not None and decimal_value(duration, f'components[{index}].duration_seconds', minimum=Decimal('0.001')) != average_duration:
                raise ValueError(f'components[{index}].duration_seconds must match its assigned scenes average; exact durations are preserved separately.')
            requests = int(request_count) if pricing and pricing.method in (ModelPricing.Method.FIXED_GENERATION, ModelPricing.Method.CREDITS_GENERATION) else exact_count
            clip_count = exact_count
            duration = str(average_duration)
        if video_generation and 'retry_method' in raw:
            retry_method = raw.get('retry_method')
            if retry_method == 'none':
                retry_allowance_total = 0
                if raw.get('retry_percentage') not in (None, '', 0, '0'):
                    raise ValueError(f'components[{index}].retry_percentage must be omitted when retry_method is none.')
            elif retry_method == 'fixed':
                fixed_retry = raw.get('retry_allowance', 0)
                if isinstance(fixed_retry, bool):
                    raise ValueError(f'components[{index}].retry_allowance must be a non-negative whole number.')
                fixed_retry_decimal = decimal_value(fixed_retry, f'components[{index}].retry_allowance', minimum=Decimal('0'))
                if fixed_retry_decimal != fixed_retry_decimal.to_integral_value():
                    raise ValueError(f'components[{index}].retry_allowance must be a non-negative whole number.')
                retry_allowance_total = int(fixed_retry_decimal)
            elif retry_method == 'percentage':
                percentage = decimal_value(raw.get('retry_percentage'), f'components[{index}].retry_percentage', minimum=Decimal('0'))
                if percentage > Decimal('1000'):
                    raise ValueError(f'components[{index}].retry_percentage cannot exceed 1000.')
                retry_allowance_total = int((Decimal(request_count) * percentage / Decimal('100')).to_integral_value(rounding=ROUND_CEILING))
            else:
                raise ValueError(f'components[{index}].retry_method must be none, fixed, or percentage.')
        components.append({
            'model': {'id': str(model.pk), 'provider': model.provider.name, 'provider_id': str(model.provider_id), 'name': model.name, 'version': model.version, 'family': model.family or None},
            'workflow': {'slug': workflow.slug, 'name': workflow.name} if workflow else None,
            'specialty': {'slug': selection['specialty'].slug, 'name': selection['specialty'].name} if selection.get('specialty') else None,
            'offering': {'id': str(selection['offering'].pk), 'name': selection['offering'].name} if selection.get('offering') else None,
            'access_route': {'id': str(access_route.pk), 'name': access_route.name, 'route_type': access_route.route_type} if access_route else None,
            'configuration': configuration, 'pricing': snapshot, 'duration_seconds': duration,
            'billing_quantities': billing_quantities,
            'clip_durations_seconds': ([clip['duration_seconds'] for clip in assigned_clips] if assigned_clips else
                [scene['expected_generated_duration_seconds'] or scene['planned_duration_seconds'] for scene in assigned_video_scenes] if assigned_video_scenes else None),
            'scene_sequences': [scene['sequence'] for scene in assigned_video_scenes] if assigned_video_scenes else None,
            'generation_requests': requests, 'clip_count': clip_count,
            'stage_id': raw.get('stage_id', 'video_generation_animation'),
            **({'scriptwriting_component': True, 'script_cost_section': raw['script_cost_section'],
                'script_cost_label': raw.get('script_cost_label') or raw['script_cost_section'],
                'script_revision_count': raw.get('script_revision_count', 1),
                'script_usage_basis': script_usage_basis}
               if script_component else {}),
            'retry_allowance': raw.get('retry_allowance', 0), 'actual_attempts': raw.get('actual_attempts'),
            'successful_attempts': raw.get('successful_attempts'), 'failed_attempts': raw.get('failed_attempts'),
            'credits_remaining': raw.get('credits_remaining'), 'credit_cost_basis': raw_inputs.get('credit_cost_basis', 'marginal_cash'),
            'subscription_plan': plan, 'credit_packages': packages,
        })
        if retry_allowance_total is not None:
            components[-1]['retry_allowance_total'] = retry_allowance_total
        for optional in ('actual_attempts', 'successful_attempts', 'failed_attempts'):
            if components[-1][optional] is None:
                del components[-1][optional]
    future_script_components = [item for item in components
        if item.get('scriptwriting_component') and item.get('script_cost_section') == 'future_refinement']
    components = [item for item in components if item not in future_script_components]
    raw_operations = raw_inputs.get('operations', [])
    if not isinstance(raw_operations, list) or len(raw_operations) > 100:
        raise ValueError('operations must be a list with no more than 100 items.')
    operations = []
    for index, raw in enumerate(raw_operations):
        if not isinstance(raw, dict) or not raw.get('operation_key'):
            raise ValueError(f'operations[{index}] requires an operation_key.')
        if {'rate', 'price', 'currency', 'unit_rate', 'pricing'} & set(raw):
            raise ValueError(f'operations[{index}] cannot contain client-supplied prices.')
        provider_id = raw.get('provider_id')
        record = _select_operation_pricing(raw['operation_key'], provider_id, at, raw.get('pricing_record_id'))
        operations.append({'operation_key': raw['operation_key'], 'stage_id': raw.get('stage_id', 'voice_audio_production'),
                           'quantity': raw.get('quantity'),
                           'duration_seconds': raw.get('duration_seconds'), 'operation_requests': raw.get('operation_requests', 1),
                           'retry_allowance': raw.get('retry_allowance', 0),
                           'actual_attempts': raw.get('actual_attempts'), 'successful_attempts': raw.get('successful_attempts'),
                           'failed_attempts': raw.get('failed_attempts'),
                           'pricing': _operation_snapshot(record) if record else None})
        for optional in ('actual_attempts', 'successful_attempts', 'failed_attempts'):
            if operations[-1][optional] is None:
                del operations[-1][optional]
    production_raw = raw_inputs.get('production', {})
    if not isinstance(production_raw, dict):
        raise ValueError('production must be an object.')
    generated_duration = Decimal('0')
    for item in components:
        if item.get('scriptwriting_component'):
            continue
        requests = decimal_value(item.get('generation_requests', 1), 'generation requests', minimum=Decimal('1'))
        clip_durations = item.get('clip_durations_seconds') or []
        if clip_durations:
            per_request_duration = sum(
                (decimal_value(value, 'clip duration', minimum=Decimal('0.001')) for value in clip_durations),
                Decimal('0'),
            ) / Decimal(len(clip_durations))
        else:
            per_request_duration = decimal_value(
                item.get('duration_seconds'), 'component duration', minimum=Decimal('0')
            )
        generated_duration += per_request_duration * requests
    if talking_flyer and not any(not item.get('scriptwriting_component') for item in components):
        generated_duration = Decimal(talking_flyer['clip_plan']['total_planned_generated_duration_seconds'])
    default_duration = production_raw.get('desired_final_duration_seconds',
        talking_flyer['clip_plan']['total_usable_duration_seconds'] if talking_flyer else
        video_generation['target_finished_duration_seconds'] if video_generation else str(generated_duration))
    production = {'desired_final_duration_seconds': default_duration,
                  'expected_usable_duration_seconds': production_raw.get('expected_usable_duration_seconds',
                    talking_flyer['clip_plan']['total_usable_duration_seconds'] if talking_flyer else
                    (str(min(generated_duration, Decimal(str(default_duration)))) if video_generation else default_duration))}
    final_duration = decimal_value(production['desired_final_duration_seconds'], 'desired final duration', minimum=Decimal('0.001'))
    if video_generation and video_generation['target_finished_duration_seconds'] is not None and Decimal(video_generation['target_finished_duration_seconds']) != final_duration:
        raise ValueError('video_generation.target_finished_duration_seconds must match production.desired_final_duration_seconds.')
    usable_duration = decimal_value(production['expected_usable_duration_seconds'], 'expected usable duration', minimum=Decimal('0'))
    if usable_duration > final_duration:
        raise ValueError('Expected usable generated footage cannot exceed desired final video duration.')
    billable_duration = generated_duration
    if usable_duration > billable_duration:
        raise ValueError('Expected usable generated footage cannot exceed total planned generation duration.')
    project_hours = decimal_value(raw_inputs.get('project_hours', '0'), 'project hours', minimum=Decimal('0'))
    tools = []
    selected_tool_ids = set()
    raw_tools = raw_inputs.get('tools', [])
    if not isinstance(raw_tools, list) or len(raw_tools) > 20:
        raise ValueError('tools must be a list with no more than 20 items.')
    selected_plan_ids = set()
    selected_subscription_price_ids = set()
    for index, raw in enumerate(raw_tools):
        if not isinstance(raw, dict):
            raise ValueError(f'tools[{index}] must be an object.')
        if {'rate', 'price', 'currency', 'pricing'} & set(raw):
            raise ValueError(f'tools[{index}] cannot contain client-supplied prices.')
        try:
            tool_record = ProductionTool.objects.get(pk=raw.get('tool_id'), is_active=True, provider__status=Provider.Status.ACTIVE)
        except (ProductionTool.DoesNotExist, ValueError, ValidationError):
            raise ValueError(f'tools[{index}] references an unavailable production tool.')
        if str(tool_record.pk) in selected_tool_ids:
            raise ValueError('Select each production tool once and combine its activities to avoid double-counting shared subscriptions.')
        selected_tool_ids.add(str(tool_record.pk))
        tool_selection = validate_catalogue_selection(specialty_slug=raw.get('specialty_slug'),
            provider_id=raw.get('provider_id'), offering_id=raw.get('offering_id', str(tool_record.offering_id) if tool_record.offering_id else None),
            plan_id=raw.get('subscription_plan_id'), model=None, at=at)
        if raw.get('offering_id') and str(tool_record.offering_id or '') != str(raw.get('offering_id')):
            raise ValueError(f'tools[{index}] offering does not match its registered tool.')
        if tool_selection.get('provider') and tool_selection['provider'].pk != tool_record.provider_id:
            raise ValueError(f'tools[{index}] provider does not match its registered tool.')
        if tool_selection.get('specialty') and (not tool_record.offering_id or not tool_record.offering.specialties.filter(pk=tool_selection['specialty'].pk).exists()):
            raise ValueError(f'tools[{index}] requires a registered offering associated with its specialty.')
        activities = raw.get('activities', tool_record.activities)
        if not isinstance(activities, list) or not activities or set(activities) - set(tool_record.activities) or len(set(activities)) != len(activities):
            raise ValueError(f'tools[{index}] activities must be valid activities for {tool_record.name}.')
        subscription, usage = None, None
        selected_plan = tool_selection.get('plan')
        if selected_plan:
            if selected_plan.pk in component_subscription_plan_ids:
                raise ValueError('A subscription plan cannot be allocated both for model credits and as a production-tool subscription in one estimate.')
            if selected_plan.pk in selected_plan_ids:
                raise ValueError('The same canonical subscription plan cannot be allocated twice in one estimate.')
            selected_plan_ids.add(selected_plan.pk)
            if selected_plan.provider_id != tool_record.provider_id:
                raise ValueError('Selected canonical plan belongs to a different production-tool provider.')
            if tool_record.offering_id and selected_plan.provider_offering_id != tool_record.offering_id:
                raise ValueError('Selected canonical plan belongs to a different production-tool offering.')
            if selected_plan.provider_offering_id and not tool_record.offering_id:
                raise ValueError('A tool must be linked to the canonical plan offering before using that plan.')
        for field, expected, target in (('subscription_pricing_id', ProductionToolPricing.CostType.SUBSCRIPTION, 'subscription'), ('usage_pricing_id', ProductionToolPricing.CostType.USAGE, 'usage')):
            price_id = raw.get(field)
            if not price_id:
                continue
            try:
                record = _effective(ProductionToolPricing.objects.filter(tool=tool_record, cost_type=expected), at).get(pk=price_id)
            except (ProductionToolPricing.DoesNotExist, ValueError):
                raise ValueError(f'tools[{index}] selected {target} price is unavailable or ineffective.')
            if target == 'subscription':
                if record.subscription_plan_id:
                    if selected_plan and selected_plan.pk != record.subscription_plan_id:
                        raise ValueError('Selected tool subscription price and canonical plan do not match.')
                    if not selected_plan:
                        selected_plan = record.subscription_plan
                        if selected_plan.pk in component_subscription_plan_ids:
                            raise ValueError('A subscription plan cannot be allocated both for model credits and as a production-tool subscription in one estimate.')
                        if selected_plan.pk in selected_plan_ids:
                            raise ValueError('The same canonical subscription plan cannot be allocated twice in one estimate.')
                        selected_plan_ids.add(selected_plan.pk)
                if selected_plan and record.subscription_plan_id != selected_plan.pk:
                    raise ValueError('A canonical subscription plan requires its linked subscription price record.')
                if selected_plan:
                    if str(record.pk) in selected_subscription_price_ids:
                        raise ValueError('The same subscription pricing record cannot be selected twice in one estimate.')
                    selected_subscription_price_ids.add(str(record.pk))
                    subscription = _canonical_plan_tool_snapshot(selected_plan, record)
                else:
                    if str(record.pk) in selected_subscription_price_ids:
                        raise ValueError('The same subscription pricing record cannot be selected twice in one estimate.')
                    selected_subscription_price_ids.add(str(record.pk))
                    subscription = _tool_price_snapshot(record)
            else: usage = _tool_price_snapshot(record)
        if selected_plan and subscription is None:
            subscription = _canonical_plan_tool_snapshot(selected_plan, None)
        if selected_plan and raw.get('subscription_pricing_id') and not subscription.get('subscription_plan_id'):
            raise ValueError('A canonical subscription plan cannot be combined with a standalone subscription rate.')
        allowance = raw.get('included_allowance_remaining')
        configured_allowance = None
        if subscription:
            configured_allowance = subscription.get('included_quantity')
            if configured_allowance in (None, ''):
                configured_allowance = subscription.get('included_credits')
        if configured_allowance in (None, '') and usage:
            configured_allowance = usage.get('included_quantity')
        if allowance in (None, ''):
            if subscription and usage and configured_allowance in (None, ''):
                raise ValueError(f'tools[{index}] requires a configured or explicitly supplied remaining allowance.')
            allowance = configured_allowance if configured_allowance not in (None, '') else '0'
        else:
            allowance = str(decimal_value(allowance, f'tools[{index}].included_allowance_remaining', minimum=Decimal('0')))
            if configured_allowance not in (None, '') and Decimal(allowance) > Decimal(str(configured_allowance)):
                raise ValueError(f'tools[{index}] remaining allowance cannot exceed the configured plan allowance.')
        manual_stage_estimate = (_has_manual_stage_estimate(raw_inputs, 'script_creative_development', tool_record.provider.name)
                                 if 'script' in activities else False)
        tools.append({'id': str(tool_record.pk), 'provider': tool_record.provider.name, 'name': tool_record.name,
            'stage_id': raw.get('stage_id', default_stage_for_activities(activities)),
            'activities': activities, 'subscription_pricing': subscription, 'usage_pricing': usage,
            'manual_stage_estimate': manual_stage_estimate,
            'offering': {'id': str(tool_record.offering_id), 'name': tool_record.offering.name} if tool_record.offering_id else None,
            'specialty': {'slug': tool_selection['specialty'].slug, 'name': tool_selection['specialty'].name} if tool_selection.get('specialty') else None,
            'usage_quantity': raw.get('usage_quantity', '0'),
            'usage_quantity_required': calculator_type == CostEstimate.CalculatorType.TALKING_FLYER and usage is not None and raw.get('usage_quantity') in (None, ''),
            'included_allowance_remaining': allowance,
            'subscription_purchased_for_project': bool(raw.get('subscription_purchased_for_project')),
            'expected_monthly_projects': raw.get('expected_monthly_projects'), 'expected_monthly_hours': raw.get('expected_monthly_hours'),
            'manual_allocation': raw.get('manual_allocation')})
    if video_generation and video_generation['script_preparation_method'] == 'ai_assisted':
        script_tool = next((item for item in tools if item['id'] == video_generation['scriptwriting_tool_id']), None)
        if not script_tool or 'script' not in script_tool['activities'] or script_tool.get('specialty', {}).get('slug') != 'scriptwriting-creative-development':
            raise ValueError('AI-assisted script preparation requires a selected scriptwriting tool with the scriptwriting specialty.')
        if not script_tool.get('subscription_pricing') and not script_tool.get('usage_pricing') and not script_tool.get('manual_stage_estimate'):
            raise ValueError('AI-assisted script preparation requires a configured subscription allocation or usage price; it cannot be treated as free.')
    overheads = []
    raw_overheads = raw_inputs.get('overheads', [])
    if not isinstance(raw_overheads, list) or len(raw_overheads) > 50:
        raise ValueError('overheads must be a list with no more than 50 items.')
    for index, raw in enumerate(raw_overheads):
        if not isinstance(raw, dict) or raw.get('category') not in ProductionOverheadPricing.Category.values:
            raise ValueError(f'overheads[{index}] requires a valid category.')
        if {'rate', 'price', 'currency', 'pricing'} & set(raw):
            raise ValueError(f'overheads[{index}] cannot contain client-supplied prices.')
        pricing = None
        if raw['category'] == ProductionOverheadPricing.Category.CUSTOM and (not raw.get('name') or raw.get('user_amount') in (None, '')):
            raise ValueError(f'overheads[{index}] custom expenses require a label and user-entered amount.')
        if raw.get('pricing_id'):
            if raw['category'] == ProductionOverheadPricing.Category.CUSTOM:
                raise ValueError(f'overheads[{index}] custom expenses cannot use configured pricing records.')
            try:
                record = _effective(ProductionOverheadPricing.objects.filter(category=raw['category']), at).get(pk=raw['pricing_id'])
            except (ProductionOverheadPricing.DoesNotExist, ValueError):
                raise ValueError(f'overheads[{index}] selected rate is unavailable or ineffective.')
            pricing = _overhead_price_snapshot(record)
        overhead = {'category': raw['category'], 'stage_id': raw.get('stage_id', 'project_cost_assumptions'),
            'name': raw.get('name') or (pricing or {}).get('name'),
            'pricing': pricing, 'quantity': raw.get('quantity'), 'subscription_purchased_for_project': bool(raw.get('subscription_purchased_for_project')),
            'expected_monthly_projects': raw.get('expected_monthly_projects'), 'expected_monthly_hours': raw.get('expected_monthly_hours')}
        if raw.get('user_amount') not in (None, ''):
            overhead['user_amount'] = str(decimal_value(raw['user_amount'], 'user overhead amount', minimum=Decimal('0')))
        overheads.append(overhead)
    fx = [serialize_exchange_rate(row) for row in get_exchange_rates(at=at)]
    linked_stage_ids = {item['stage_id'] for item in components + operations + tools}
    stages = validate_production_stages(raw_inputs.get('production_stages'), output_currency=output_currency,
                                        linked_stage_ids=linked_stage_ids)
    for item in components + operations + tools + overheads:
        if item.get('stage_id') not in STAGE_IDS:
            raise ValueError('Every cost item must reference a supported production stage.')
    for index, stage in enumerate(stages):
        if stage['selection_mode'] == 'tool' and stage['stage_id'] not in linked_stage_ids:
            # Keep the selection so the engine can return a transparent incomplete-stage message.
            continue
    contingency = validate_contingency(raw_inputs.get('contingency'))
    if raw_inputs.get('selling_price_method') is not None:
        selling_method = raw_inputs.get('selling_price_method')
        if selling_method not in ('markup', 'target_margin', 'fixed_price', 'none'):
            raise ValueError('selling_price_method must be markup, target_margin, fixed_price, or none.')
        if any(raw_inputs.get(key) is not None for key in ('markup_percentage', 'target_margin_percentage', 'fixed_selling_price')):
            raise ValueError('Use either selling_price_method/value or the legacy pricing fields, not both.')
        selling_value = raw_inputs.get('selling_price_value')
        if selling_method == 'none':
            if selling_value not in (None, ''):
                raise ValueError('selling_price_value must be omitted when selling_price_method is none.')
            markup_percentage = target_margin_percentage = fixed_selling_price = None
        elif selling_method == 'markup':
            markup_percentage = decimal_value(selling_value, 'selling price markup', minimum=Decimal('0'))
            target_margin_percentage = fixed_selling_price = None
        elif selling_method == 'target_margin':
            target_margin_percentage = decimal_value(selling_value, 'target profit margin', minimum=Decimal('0'))
            if target_margin_percentage >= Decimal('100'):
                raise ValueError('Target profit margin must be less than 100%.')
            markup_percentage = fixed_selling_price = None
        else:
            fixed_selling_price = decimal_value(selling_value, 'fixed selling price', minimum=Decimal('0'))
            markup_percentage = target_margin_percentage = None
    else:
        markup_percentage = raw_inputs.get('markup_percentage')
        target_margin_percentage = raw_inputs.get('target_margin_percentage')
        fixed_selling_price = raw_inputs.get('fixed_selling_price')
    prepared = {
        'components': components, 'operations': operations, 'tools': tools, 'overheads': overheads,
        'future_script_components': future_script_components,
        'production_stages': stages, 'contingency': contingency,
        'production': production, 'project_hours': str(project_hours), 'exchange_rates': fx,
        'output_currency': output_currency, 'as_of': at.isoformat(),
        'calculator_type': calculator_type, 'talking_flyer': talking_flyer, 'video_generation': video_generation,
        'precalculation_warnings': sorted(set(compatibility_warnings)),
        'max_exchange_rate_age_days': 7,
        'markup_percentage': markup_percentage,
        'target_margin_percentage': target_margin_percentage,
        'fixed_selling_price': fixed_selling_price,
        'credit_cost_basis': raw_inputs.get('credit_cost_basis', 'marginal_cash'),
    }
    if calculator_type == CostEstimate.CalculatorType.TALKING_FLYER and talking_flyer_requirements is not None:
        from apps.pricing.item_costing import resolve_talking_flyer_item_costs
        prepared['production_item_costs'] = resolve_talking_flyer_item_costs(
            talking_flyer_requirements, at=at, owner=requirements_owner,
        )
        prepared['production_scenes'] = list(talking_flyer_requirements.scenes.order_by('pk').values('id', 'name'))
    return prepared


def _json_safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


@transaction.atomic
def estimate_production_cost(raw_inputs: dict, *, save_snapshot=True, owner=None, project=None,
                             talking_flyer_requirements=None, requirements_owner=None) -> tuple[dict, CostEstimate | None]:
    prepared = prepare_estimate_inputs(raw_inputs, talking_flyer_requirements=talking_flyer_requirements,
        requirements_owner=requirements_owner)
    engine = ProductionCostEngine()
    result = engine.calculate(prepared)
    if prepared.get('calculator_type') == CostEstimate.CalculatorType.TALKING_FLYER:
        script_lines = [line for line in result.get('model_costs', []) if line.get('script_cost_section')]
        initial_lines = [line for line in script_lines if line.get('script_cost_section') == 'historical_initial']
        revision_lines = [line for line in script_lines if line.get('script_cost_section') == 'historical_revisions']
        def script_group(lines):
            known = sum((Decimal(str(line['known_cost'])) for line in lines if line.get('known_cost') is not None), Decimal('0'))
            complete = bool(lines) and all(line.get('status') == 'priced' and line.get('known_cost') is not None for line in lines)
            return {'status': 'complete' if complete else 'incomplete' if lines else 'not_selected',
                'known_cost': str(known) if lines else None, 'total_cost': str(known) if complete else None,
                'currency': prepared['output_currency'], 'lines': lines}
        initial = script_group(initial_lines)
        revisions = script_group(revision_lines)
        source_method = prepared['talking_flyer']['script_preparation_method']
        if source_method == 'ai_assisted':
            historical_known = sum((Decimal(value) for value in (initial['known_cost'], revisions['known_cost']) if value is not None), Decimal('0'))
            has_original_brief = any(prepared['talking_flyer'][key].strip() for key in ('project_idea', 'original_prompt', 'additional_context', 'script'))
            historical_complete = (initial['status'] == 'complete' and has_original_brief and
                (prepared['talking_flyer']['revision_rounds'] == 0 or revisions['status'] == 'complete'))
            historical = {'status': 'complete' if historical_complete else 'incomplete',
                'initial_generation': initial, 'revision_cost': revisions,
                'known_cost': str(historical_known), 'total_cost': str(historical_known) if historical_complete else None,
                'currency': prepared['output_currency'],
                'basis': 'Reconstructed estimate from selected catalogue pricing and supplied or text-based token assumptions; not an observed transaction.',
                'missing_information': ([] if has_original_brief else ['Enter the script, original idea, prompt, or context so the initial input usage can be meaningfully estimated.'])}
        elif source_method == 'manual':
            stage = next((row for row in result.get('production_stages', []) if row.get('stage_id') == 'script_creative_development'), {})
            manual_known = stage.get('total_stage_cost') if stage.get('total_stage_cost') is not None else '0.00'
            historical = {'status': 'complete',
                'initial_generation': {'status': 'no_ai_charge', 'total_cost': '0.00', 'currency': prepared['output_currency']},
                'revision_cost': {'status': 'no_ai_charge', 'total_cost': '0.00', 'currency': prepared['output_currency']},
                'known_cost': manual_known, 'total_cost': manual_known,
                'currency': prepared['output_currency'],
                'basis': 'No AI service charge; manual or human writing cost is included only when entered as stage labour or expense.'}
        else:
            historical = {'status': 'complete', 'initial_generation': {'status': 'not_applicable', 'total_cost': '0.00', 'currency': prepared['output_currency']},
                'revision_cost': {'status': 'not_applicable', 'total_cost': '0.00', 'currency': prepared['output_currency']},
                'known_cost': '0.00', 'total_cost': '0.00', 'currency': prepared['output_currency'],
                'basis': 'An existing script is recorded with no script-generation charge in this estimate.'}
        future_lines = prepared.get('future_script_components', [])
        if future_lines:
            future_input = dict(prepared)
            future_input.update({'components': future_lines, 'operations': [], 'tools': [], 'overheads': [],
                'production_stages': [{'stage_id': 'script_creative_development', 'stage_name': 'Script & Creative Development',
                    'selection_mode': 'tool', 'labour': {'method': 'none', 'hours': '0', 'rate': '0', 'amount': '0', 'currency': prepared['output_currency']}, 'expenses': []}],
                'future_script_components': []})
            future_result = engine.calculate(future_input)
            future_commercial = future_result['commercial']
            future = {'status': future_result['status'],
                'total_cost': future_commercial.get('total_economic_production_cost'),
                'known_cost': future_commercial.get('known_partial_cost') or future_result.get('known_partial_subtotal'),
                'currency': prepared['output_currency'], 'lines': future_result.get('model_costs', []),
                'rounds': prepared['future_script_components'][0].get('script_revision_count'),
                'basis': 'Separate projection for additional writing; excluded from historical and current production totals.',
                'missing_information': future_result.get('missing_information', [])}
        else:
            future_rounds = prepared['talking_flyer']['future_refinement_rounds']
            future = ({'status': 'incomplete', 'total_cost': None, 'known_cost': None,
                'currency': prepared['output_currency'], 'lines': [], 'rounds': future_rounds,
                'basis': 'A writing service and applicable catalogue price are required to estimate planned refinement.',
                'missing_information': ['Select an active scriptwriting model or tool with applicable pricing.']}
                if future_rounds else {'status': 'not_planned', 'total_cost': '0.00', 'known_cost': '0.00',
                    'currency': prepared['output_currency'], 'lines': [], 'rounds': 0,
                    'basis': 'No additional refinement rounds are currently planned.'})
        result['script_cost_estimates'] = {'historical_creation': historical,
            'additional_refinement': future,
            'usage_estimation': {'tokens_per_word': str(getattr(settings, 'TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD', '1.33')),
                'method': 'Ceiling of relevant whitespace-separated word counts multiplied by the configured token-per-word assumption; user-entered token quantities override this estimate.'}}
    if prepared.get('production_item_costs'):
        item_lines = []
        item_missing = []
        item_stage_totals = {}
        incomplete_item_stages = set()

        def mark_item_incomplete(item, line, reason):
            line['cost_status'] = 'incomplete'
            line['cost_incomplete_reason'] = reason
            item_missing.append(f'{item["stage_id"]}: {item["item_name"]} has no reliable item-level amount. {reason}')
            incomplete_item_stages.add(item['stage_id'])
            stage_line = next((stage for stage in result.get('production_stages', [])
                if stage.get('stage_id') == item.get('stage_id')), None)
            if stage_line is not None:
                existing_known = stage_line.get('total_stage_cost')
                if existing_known is None:
                    existing_known = stage_line.get('known_stage_cost')
                stage_line['known_stage_cost'] = existing_known
                if existing_known is not None:
                    stage_line['known_stage_cost_exact'] = str(existing_known)
                stage_line['total_stage_cost'] = None
                stage_line['status'] = 'incomplete'
                stage_line['missing_information'] = list(dict.fromkeys([
                    *stage_line.get('missing_information', []), reason]))

        def convert_item_amount(amount, currency, item_name):
            missing_conversion = []
            converted, exchange_rate = engine._fx(amount, currency, prepared['output_currency'],
                prepared['exchange_rates'], prepared['as_of'], prepared['max_exchange_rate_age_days'],
                missing_conversion, f'production requirement item {item_name}')
            return converted, exchange_rate, missing_conversion[0] if missing_conversion else None

        for item in prepared['production_item_costs']:
            line = dict(item)
            line['estimated_cost'] = None
            line['estimated_currency'] = prepared['output_currency']
            line['cost_status'] = 'not_selected'
            if item.get('catalogue_selection') is not None:
                pricing = item.get('pricing') or {}
                rate = pricing.get('rate')
                assumptions = item.get('assumptions') or {}
                selection = item.get('catalogue_selection') or {}
                quantity = assumptions.get('billable_quantity') or assumptions.get('quantity')
                sourcing_method = assumptions.get('sourcing_method')
                existing_asset = item.get('item_type') == 'asset' and (
                    sourcing_method == 'existing_asset' or selection.get('assumptions', {}).get('exists_already') is True
                )
                calculated = None
                cost_reason = None
                if rate is not None and Decimal(str(rate)) == 0:
                    line['estimated_cost'] = '0.00'
                    line['cost_status'] = 'priced_zero'
                    line['cost_basis'] = f'Explicit zero-price record {pricing.get("id")}.'
                elif existing_asset:
                    line['estimated_cost'] = '0.00'
                    line['cost_status'] = 'priced_zero'
                    line['cost_basis'] = 'Existing/user-supplied asset; no external creation or licence charge.'
                elif pricing.get('method') == 'formula':
                    try:
                        formula_quantities = assumptions.get('formula_quantities') or {}
                        formula_result = calculate_formula(pricing['formula_spec'], formula_quantities)
                        if formula_result['total'] is None:
                            cost_reason = 'Missing formula quantities: ' + ', '.join(formula_result['missing_quantities'])
                        else:
                            calculated = formula_result['total']
                    except (KeyError, TypeError, ValueError) as exc:
                        cost_reason = f'The selected formula could not be calculated: {exc}'
                elif selection.get('entity_type') == 'tool':
                    if quantity is None:
                        cost_reason = 'Asset or service quantity is not supplied.'
                    else:
                        billable = Decimal(str(quantity))
                        method = pricing.get('method')
                        if method == 'per_unit':
                            calculated = Decimal(str(rate)) * billable
                        elif method == 'per_1000_units':
                            calculated = Decimal(str(rate)) * billable / Decimal('1000')
                        elif method == 'fixed_project':
                            calculated = Decimal(str(rate))
                        elif method == 'monthly_subscription':
                            cost_reason = 'A monthly subscription is an access cost, not a per-asset usage charge.'
                        else:
                            cost_reason = f"Unsupported tool pricing method {method or 'not recorded'}."
                elif selection.get('entity_type') == 'model':
                    if quantity is None:
                        cost_reason = 'Output quantity or generation count is not supplied.'
                    else:
                        method = pricing.get('method')
                        if method in ('fixed_generation', 'fixed_per_generation'):
                            calculated = Decimal(str(rate)) * Decimal(str(quantity))
                        elif method == 'per_second':
                            billed_seconds = engine._billed_seconds(Decimal(str(quantity)), pricing)
                            calculated = Decimal(str(rate)) * billed_seconds
                        else:
                            cost_reason = f"Unsupported item-level model pricing method {method or 'not recorded'}."
                if calculated is not None and pricing.get('currency') != prepared['output_currency']:
                    converted, exchange_rate, conversion_error = convert_item_amount(
                        calculated, pricing['currency'], item.get('item_name', 'asset'))
                    if converted is None:
                        calculated = None
                        cost_reason = conversion_error
                    else:
                        calculated = converted
                        line['exchange_rate'] = exchange_rate
                if calculated is not None:
                    line['estimated_cost'] = str(calculated.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                    line['estimated_cost_exact'] = _exact_amount(calculated)
                    line['cost_status'] = 'priced'
                    line['cost_basis'] = f"Verified catalogue rate record {pricing.get('id')}."
                    item_stage_totals[item['stage_id']] = (
                        item_stage_totals.get(item['stage_id'], Decimal('0')) + calculated
                    )
                elif line['cost_status'] == 'not_selected':
                    mark_item_incomplete(item, line, cost_reason or item.get('incomplete_reason') or (
                        'The selected item has a non-zero price, but its item-level amount is not calculated by the current estimate contract.'
                    ))
            elif item.get('resolution_status') == 'not_selected' and item.get('stage_id') == 'image_visual_assets':
                if item.get('relationships', {}).get('exists_already'):
                    line['estimated_cost'] = '0.00'
                    line['cost_status'] = 'priced_zero'
                    line['cost_basis'] = 'Existing/user-supplied asset; no external creation or licence charge.'
                else:
                    mark_item_incomplete(item, line,
                        'No catalogue price or existing-asset sourcing selection is recorded for this visual asset.')
            item_lines.append(line)
        result['production_item_costs'] = item_lines
        for stage_id, item_total in item_stage_totals.items():
            stage_line = next((stage for stage in result.get('production_stages', [])
                if stage.get('stage_id') == stage_id), None)
            if stage_line is not None:
                existing = stage_line.get('total_stage_cost')
                if stage_id in incomplete_item_stages and existing in (None, ''):
                    existing = stage_line.get('known_stage_cost')
                combined = item_total if existing in (None, '') else item_total + Decimal(str(existing))
                if stage_id in incomplete_item_stages:
                    stage_line['known_stage_cost'] = str(combined.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                    stage_line['known_stage_cost_exact'] = _exact_amount(combined)
                    stage_line['total_stage_cost'] = None
                    stage_line['status'] = 'incomplete'
                else:
                    stage_line['total_stage_cost'] = str(combined.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                    stage_line['total_stage_cost_exact'] = _exact_amount(combined)
                    stage_line['status'] = 'priced'
        if item_stage_totals:
            item_total = sum(item_stage_totals.values(), Decimal('0'))
            known_partial = Decimal(str(result.get('known_partial_subtotal') or '0')) + item_total
            result['known_partial_subtotal'] = str(known_partial.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            result['known_partial_subtotal_exact'] = _exact_amount(known_partial)
            commercial = result['commercial']
            economic = Decimal(str(commercial.get('total_economic_production_cost') or '0'))
            estimated = Decimal(str(commercial.get('total_estimated_production_cost') or '0'))
            total_economic = economic + item_total
            total_estimated = estimated + item_total
            commercial['total_economic_production_cost'] = str(total_economic.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            commercial['total_economic_production_cost_exact'] = _exact_amount(total_economic)
            commercial['total_estimated_production_cost'] = str(total_estimated.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            commercial['total_estimated_production_cost_exact'] = _exact_amount(total_estimated)
            commercial['known_partial_cost'] = result['known_partial_subtotal']
            commercial['known_partial_cost_exact'] = result['known_partial_subtotal_exact']
            commercial['additional_cash_expenditure'] = str((
                Decimal(str(commercial.get('additional_cash_expenditure') or '0')) + item_total
            ).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
        if item_missing:
            result['status'] = 'incomplete'
            result['missing_information'] = list(dict.fromkeys([*result.get('missing_information', []), *item_missing]))
            result['commercial'].update({
                'status': 'incomplete',
                'total_economic_production_cost': None,
                'total_estimated_production_cost': None,
                'cost_per_finished_video': None,
                'cost_per_finished_video_second': None,
                'suggested_selling_price': None,
                'gross_profit': None,
                'gross_margin_percentage': None,
                'known_partial_cost': result.get('known_partial_subtotal'),
                'missing_information': result['missing_information'],
            })
    if prepared.get('production_scenes') is not None:
        scene_costs = {}
        for scene in prepared['production_scenes']:
            scene_id = str(scene['id'])
            scene_costs[scene_id] = {
                'scene_id': scene_id, 'scene_name': scene['name'], 'known_cost': Decimal('0'),
                'complete': True, 'item_costs': [],
            }
        for item in result.get('production_item_costs', []):
            if item.get('item_type') != 'asset':
                continue
            for scene in item.get('relationships', {}).get('scene_details', []):
                scene_id = str(scene['id'])
                scene_cost = scene_costs.setdefault(scene_id, {
                    'scene_id': scene_id, 'scene_name': scene.get('name') or 'Scene',
                    'known_cost': Decimal('0'), 'complete': True, 'item_costs': [],
                })
                amount = item.get('estimated_cost')
                priced = item.get('cost_status') in ('priced', 'priced_zero') and amount is not None
                if priced:
                    scene_cost['known_cost'] += Decimal(str(amount))
                else:
                    scene_cost['complete'] = False
                scene_cost['item_costs'].append({
                    'item_id': item['item_id'], 'item_name': item['item_name'],
                    'estimated_cost': amount if priced else None,
                    'estimated_cost_exact': item.get('estimated_cost_exact') if priced else None,
                    'cost_status': item.get('cost_status'),
                    'shared': item.get('relationships', {}).get('shared', False),
                })
        result['production_scene_costs'] = [{
            'scene_id': scene['scene_id'], 'scene_name': scene['scene_name'],
            'total_cost': (str(scene['known_cost'].quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                           if scene['complete'] else None),
            'total_cost_exact': _exact_amount(scene['known_cost']) if scene['complete'] else None,
            'known_partial_cost': str(scene['known_cost'].quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'known_partial_cost_exact': _exact_amount(scene['known_cost']),
            'currency': prepared['output_currency'],
            'status': 'complete' if scene['complete'] else 'incomplete',
            'item_costs': scene['item_costs'],
        } for scene in sorted(scene_costs.values(), key=lambda row: (row['scene_name'], row['scene_id']))]
    result['calculator_type'] = prepared['calculator_type']
    if save_snapshot and (owner is None or project is None):
        raise ValueError('Saving an estimate requires an authenticated owner and project.')
    resolved_inputs = dict(raw_inputs)
    resolved_inputs['calculator_type'] = prepared['calculator_type']
    if prepared['calculator_type'] == CostEstimate.CalculatorType.VIDEO_GENERATION:
        resolved_inputs['video_generation'] = _json_safe(prepared['video_generation'])
    resolved_inputs['resolved_snapshot'] = _json_safe(prepared)
    snapshot = CostEstimate.objects.create(owner=owner, project=project, calculator_type=prepared['calculator_type'],
        inputs=_json_safe(resolved_inputs), result=_json_safe(result)) if save_snapshot else None
    return result, snapshot


def get_test_interface_data() -> dict:
    at = timezone.now()
    models = VideoModel.objects.filter(status=VideoModel.Status.ACTIVE, provider__status='active').select_related('provider').prefetch_related('workflows')
    model_data = [{'id': str(model.pk), 'name': model.name, 'slug': model.slug, 'version': model.version,
                        'provider': model.provider.name, 'provider_id': str(model.provider_id),
                        'provider_slug': model.provider.slug,
                        'production_stages': model.production_stages,
                        'calculator_types': model.calculator_types,
                        'workflows': [{'slug': wf.slug, 'name': wf.name} for wf in model.workflows.filter(is_active=True)]}
                       for model in models]
    tools = []
    for tool in ProductionTool.objects.filter(is_active=True, provider__status=Provider.Status.ACTIVE).select_related('provider'):
        prices = _effective(ProductionToolPricing.objects.filter(tool=tool), at)
        tools.append({'id': str(tool.pk), 'name': tool.name, 'provider': tool.provider.name,
            'provider_website_url': tool.provider.website_url or None, 'kind': tool.kind,
            'provider_id': str(tool.provider_id), 'offering_id': str(tool.offering_id) if tool.offering_id else None,
            'offering_name': tool.offering.name if tool.offering_id else None,
            'specialties': list(tool.offering.specialties.filter(is_active=True).values_list('slug', flat=True)) if tool.offering_id else [],
            'activities': tool.activities, 'production_stages': tool.production_stages,
            'calculator_types': tool.calculator_types,
            'pricing': [_tool_price_snapshot(row) for row in prices]})
    overheads = [_overhead_price_snapshot(row) for row in _effective(ProductionOverheadPricing.objects.all(), at)]
    return {'models': model_data, 'tools': tools, 'overheads': overheads,
            'overhead_categories': list(ProductionOverheadPricing.Category.choices),
            'providers': list(Provider.objects.filter(status=Provider.Status.ACTIVE).order_by('name').values_list('id', 'name')),
            'currencies': ['USD', 'NGN', 'EUR', 'GBP', 'CNY'],
            'plans': [{ 'id': str(item.pk), 'provider_id': str(item.provider_id), 'provider': item.provider.name, 'name': item.name }
                      for item in _effective(SubscriptionPlan.objects.select_related('provider'), at)],
            'pricing_count': _effective(ModelPricing.objects.all(), at).count(),
            'operation_count': _effective(OperationPricing.objects.all(), at).count()}
