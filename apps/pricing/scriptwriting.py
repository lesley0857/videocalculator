"""Server-side scriptwriting comparisons derived from effective catalogue records."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.pricing.formulae import calculate_formula
from apps.pricing.models import ModelPricing, SubscriptionPlan
from apps.video_registry.models import AccessRoute, Capability, Provider, VideoModel


SCRIPT_STAGE = 'script_creative_development'
SCRIPT_SPECIALTY = 'scriptwriting-creative-development'
TEXT_WORKFLOW = 'text-generation'


def _effective(queryset, at):
    return queryset.filter(is_active=True, effective_from__lte=at).filter(
        Q(effective_until__isnull=True) | Q(effective_until__gt=at))


def _word_count(value):
    return len(value.split())


def estimate_context_word_count(value):
    if isinstance(value, str):
        return _word_count(value)
    if isinstance(value, dict):
        return sum(estimate_context_word_count(item) for key, item in value.items()
                   if key not in ('id', 'scene_ids', 'character_id'))
    if isinstance(value, list):
        return sum(estimate_context_word_count(item) for item in value)
    return 0


def estimated_text_token_quantity(key, *, input_tokens, output_tokens):
    normalized = key.lower()
    if 'token' not in normalized or 'cache' in normalized:
        return None
    if 'input' in normalized or 'prompt' in normalized:
        return input_tokens
    if 'output' in normalized or 'completion' in normalized:
        return output_tokens
    return None


def _estimated_quantities(formula, *, input_tokens, output_tokens, scale=1):
    quantities = {}
    missing = []
    for component in formula['components']:
        key = component['quantity_key']
        normalized = key.lower()
        token_quantity = estimated_text_token_quantity(
            key, input_tokens=input_tokens, output_tokens=output_tokens)
        if token_quantity is not None:
            quantities[key] = str(token_quantity)
        elif 'generation_requests' in normalized or normalized == 'requests':
            quantities[key] = '1'
        elif component['optional']:
            quantities[key] = '0'
        else:
            missing.append(key)
        if key in quantities and scale > 1 and not component['per_attempt']:
            quantities[key] = str(Decimal(quantities[key]) * Decimal(scale))
    return quantities, missing


def _formula_cost(price, *, input_tokens, output_tokens, attempts=1, scale=1):
    spec = price.formula_spec
    quantities, missing = _estimated_quantities(
        spec, input_tokens=input_tokens, output_tokens=output_tokens, scale=scale)
    if missing:
        return None, f'Required formula quantity is not estimated by the script calculator: {", ".join(missing)}.'
    try:
        result = calculate_formula(spec, quantities, attempts=attempts)
    except ValueError as exc:
        return None, f'The selected catalogue formula cannot be calculated from script text: {exc}'
    if result['total'] is None:
        return None, 'The catalogue formula requires usage data that is not available from the entered script.'
    return result['total'], None


def _estimate_price(price, *, words, context_words, modification_words, rounds, ratio):
    if words <= 0:
        return {'status': 'incomplete', 'reason': 'Enter or paste a script to calculate an estimate.',
                'initial_cost': None, 'revision_cost': None, 'total_cost': None,
                'currency': price.currency, 'assumptions': None}
    initial_input = int((Decimal(words + context_words) * ratio).to_integral_value(rounding=ROUND_CEILING))
    output = int((Decimal(words) * ratio).to_integral_value(rounding=ROUND_CEILING))
    revision_input = int((Decimal(words + context_words + modification_words) * ratio).to_integral_value(rounding=ROUND_CEILING))
    if price.method == ModelPricing.Method.FORMULA:
        initial, reason = _formula_cost(price, input_tokens=initial_input, output_tokens=output)
        if reason:
            return {'status': 'incomplete', 'reason': reason, 'initial_cost': None,
                    'revision_cost': None, 'total_cost': None, 'currency': price.currency,
                    'assumptions': {'input_tokens': initial_input, 'output_tokens': output,
                                    'revision_input_tokens': revision_input, 'revision_rounds': rounds}}
        revision = Decimal('0')
        if rounds:
            revision, reason = _formula_cost(price, input_tokens=revision_input, output_tokens=output,
                attempts=rounds, scale=rounds)
            if reason:
                return {'status': 'incomplete', 'reason': reason, 'initial_cost': str(initial),
                        'revision_cost': None, 'total_cost': None, 'currency': price.currency,
                        'assumptions': {'input_tokens': initial_input, 'output_tokens': output,
                                        'revision_input_tokens': revision_input, 'revision_rounds': rounds}}
    elif price.method == ModelPricing.Method.FIXED_GENERATION:
        initial = Decimal(price.rate)
        revision = Decimal(price.rate) * rounds
    elif price.method in (ModelPricing.Method.CREDITS_GENERATION, ModelPricing.Method.CREDITS_SECOND):
        return {'status': 'incomplete', 'reason': 'This price is denominated in provider credits; no compatible active credit package is available for a cash estimate.',
                'initial_cost': None, 'revision_cost': None, 'total_cost': None,
                'currency': price.currency,
                'assumptions': {'input_tokens': initial_input, 'output_tokens': output,
                                'revision_input_tokens': revision_input, 'revision_rounds': rounds}}
    else:
        return {'status': 'incomplete', 'reason': 'This pricing method is not supported for script text.',
                'initial_cost': None, 'revision_cost': None, 'total_cost': None,
                'currency': price.currency, 'assumptions': None}
    if price.currency == 'CRD':
        return {'status': 'incomplete', 'reason': 'The catalogue rate is in provider credits; this comparison does not imply a cash price.',
                'initial_cost': None, 'revision_cost': None, 'total_cost': None,
                'currency': price.currency,
                'assumptions': {'input_tokens': initial_input, 'output_tokens': output,
                                'revision_input_tokens': revision_input, 'revision_rounds': rounds}}
    total = initial + revision
    return {'status': 'calculated', 'reason': None,
            'initial_cost': str(initial.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'revision_cost': str(revision.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'total_cost': str(total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
            'currency': price.currency,
            'assumptions': {'input_tokens': initial_input, 'output_tokens': output,
                            'revision_input_tokens': revision_input, 'revision_rounds': rounds,
                            'tokens_per_word': str(ratio), 'basis': 'Estimated from script, production requirements, and requested changes.'}}


def compare_scriptwriting_options(*, script, requested_changes='', production_requirements=None,
                                  revision_rounds=0, at=None):
    """Return one server-priced candidate per active model/route/effective price."""
    at = at or timezone.now()
    words = _word_count(script)
    modification_words = _word_count(requested_changes)
    context_words = estimate_context_word_count(production_requirements or {})
    ratio = Decimal(str(getattr(settings, 'TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD', '1.33')))
    if not ratio.is_finite() or ratio <= 0:
        raise ValueError('TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD must be a positive decimal.')

    models = VideoModel.objects.filter(status=VideoModel.Status.ACTIVE,
        provider__status=Provider.Status.ACTIVE).select_related('provider').prefetch_related('workflows', 'offerings')
    options = []
    for model in models:
        if not isinstance(model.production_stages, list) or SCRIPT_STAGE not in model.production_stages:
            continue
        workflow_ids = list(model.workflows.filter(is_active=True).filter(
            Q(slug=TEXT_WORKFLOW) | Q(slug__isnull=True)).values_list('pk', flat=True))
        capabilities = [{
            'name': capability.label, 'status': capability.status,
            'value': capability.value, 'unit': capability.unit,
            'notes': capability.notes,
            'source_url': capability.evidence.filter(status='current').values_list(
                'source_url', flat=True).first(),
        } for capability in Capability.objects.filter(model=model, is_active=True,
            workflow_id__in=workflow_ids).order_by('label')]
        routes = AccessRoute.objects.filter(video_models=model, is_active=True,
            offering__is_active=True, offering__provider__status=Provider.Status.ACTIVE).select_related(
            'offering__provider', 'subscription_plan')
        for route in routes:
            prices = list(_effective(ModelPricing.objects.filter(video_model=model, access_route=route).filter(
                Q(workflow_id__in=workflow_ids) | Q(workflow__isnull=True)), at).order_by(
                '-effective_from'))
            if not prices:
                options.append({
                    'id': f'{model.pk}:{route.pk}:unpriced', 'provider': model.provider.name,
                    'provider_id': str(model.provider_id), 'model': model.name, 'model_id': str(model.pk),
                    'version': model.version, 'model_description': model.description,
                    'capabilities': capabilities,
                    'capabilities_url': model.api_documentation_url or model.documentation_url,
                    'offering': route.offering.name, 'offering_id': str(route.offering_id),
                    'access_route': route.name, 'access_route_id': str(route.pk),
                    'route_type': route.route_type, 'access_method': route.pricing_method,
                    'plan': None, 'pricing_record_id': None, 'pricing': None,
                    'pricing_status': 'missing', 'estimate': {'status': 'incomplete',
                    'reason': 'No effective price is recorded for this model and access route.',
                    'initial_cost': None, 'revision_cost': None, 'total_cost': None,
                    'currency': None, 'assumptions': None}})
                continue
            for price in prices:
                estimate = _estimate_price(price, words=words, context_words=context_words,
                    modification_words=modification_words, rounds=revision_rounds, ratio=ratio)
                options.append({
                    'id': f'{model.pk}:{route.pk}:{price.pk}', 'provider': model.provider.name,
                    'provider_id': str(model.provider_id), 'model': model.name, 'model_id': str(model.pk),
                    'version': model.version, 'model_description': model.description,
                    'capabilities': capabilities,
                    'capabilities_url': model.api_documentation_url or model.documentation_url,
                    'offering': route.offering.name, 'offering_id': str(route.offering_id),
                    'access_route': route.name, 'access_route_id': str(route.pk),
                    'route_type': route.route_type, 'access_method': route.pricing_method,
                    'plan': ({'id': str(route.subscription_plan_id), 'name': route.subscription_plan.name,
                        'period': route.subscription_plan.period,
                        'price': str(route.subscription_plan.subscription_price),
                        'currency': route.subscription_plan.currency,
                        'allowance': str(route.subscription_plan.included_quantity)
                            if route.subscription_plan.included_quantity is not None else None,
                        'allowance_unit': route.subscription_plan.included_unit or None}
                        if route.subscription_plan_id and route.subscription_plan.is_effective(at) else None),
                    'pricing_record_id': str(price.pk),
                    'pricing': {'method': price.method, 'rate': str(price.rate) if price.rate is not None else None,
                        'unit': price.unit, 'currency': price.currency, 'formula_spec': price.formula_spec,
                        'verification_status': price.verification_status, 'source_url': price.source_url,
                        'checked_at': price.checked_at.isoformat() if price.checked_at else None,
                        'evidence_description': price.evidence_description,
                        'effective_from': price.effective_from.isoformat(),
                        'effective_until': price.effective_until.isoformat() if price.effective_until else None},
                    'pricing_status': price.verification_status, 'estimate': estimate})

    provider_rows = Provider.objects.filter(specialties__slug=SCRIPT_SPECIALTY,
        specialties__is_active=True, status=Provider.Status.ACTIVE).values_list('pk', flat=True).distinct()
    plans = []
    provider_ids = list(provider_rows)
    plan_rows = SubscriptionPlan.objects.filter(provider_id__in=provider_ids).select_related(
        'provider', 'provider_offering').prefetch_related('provider_offering__specialties').order_by(
        'provider__name', 'subscription_price')
    for plan in plan_rows:
        if plan.provider_offering_id and not plan.provider_offering.specialties.filter(
                slug=SCRIPT_SPECIALTY, is_active=True).exists():
            continue
        plans.append({'provider': plan.provider.name, 'provider_id': str(plan.provider_id),
            'offering': plan.provider_offering.name if plan.provider_offering_id else None,
            'name': plan.name, 'period': plan.period, 'price': str(plan.subscription_price),
            'currency': plan.currency, 'included_credits': str(plan.included_credits)
                if plan.included_credits is not None else None,
            'included_quantity': str(plan.included_quantity) if plan.included_quantity is not None else None,
            'included_unit': plan.included_unit or None, 'terms': plan.terms, 'notes': plan.notes,
            'is_current': plan.is_effective(at), 'verification_status': plan.verification_status,
            'source_url': plan.source_url, 'checked_at': plan.checked_at.isoformat() if plan.checked_at else None})
    packages = []
    provider_records = Provider.objects.filter(pk__in=provider_ids).order_by('name')
    for provider in provider_records:
        offerings = provider.offerings.filter(is_active=True,
            specialties__slug=SCRIPT_SPECIALTY, specialties__is_active=True).distinct().order_by('name')
        packages.append({
            'provider': provider.name,
            'description': provider.description,
            'website_url': provider.website_url or None,
            'offerings': [{
                'name': offering.name,
                'offering_type': offering.offering_type,
                'description': offering.description,
                'website_url': offering.website_url or None,
                'reference_url': offering.reference_url or None,
                'notes': offering.notes,
            } for offering in offerings],
        })
    return {'as_of': at.isoformat(), 'word_count': words, 'revision_rounds': revision_rounds,
            'options': options, 'subscription_plans': plans, 'provider_packages': packages,
            'assumptions': {'tokens_per_word': str(ratio),
                'input_context_words': context_words, 'requested_change_words': modification_words,
                'project_cost_basis': 'Subscription price is access cost, not a per-script charge.'}}
