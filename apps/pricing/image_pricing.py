"""Server-side estimates for catalogued image-generation and visual-asset prices."""
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone
from django.db.models import Q

from apps.pricing.engines.production_cost import ProductionCostEngine, decimal_value
from apps.pricing.formulae import calculate_formula
from apps.pricing.models import ModelPricing, ProductionTool, ProductionToolPricing
from apps.pricing.services import _effective, _evidence, _pricing_snapshot, _tool_price_snapshot, get_exchange_rates
from apps.video_registry.models import AccessRoute, Provider, Specialty, VideoModel, Workflow


IMAGE_STAGE = 'image_visual_assets'
IMAGE_SPECIALTY = 'image-visual-asset-creation'
IMAGE_WORKFLOW = 'image-generation'
IMAGE_COUNT_KEYS = {'image_count', 'images', 'generation_requests', 'image_output_count'}
MAX_IMAGES = 1000
MAX_TOKENS_PER_OUTPUT = Decimal('1000000000')


def _whole_quantity(value, field, *, minimum=0):
    number = decimal_value(value, field, minimum=Decimal(minimum))
    if number != number.to_integral_value() or number > MAX_IMAGES:
        raise ValueError(f'{field} must be a whole number from {minimum} to {MAX_IMAGES}.')
    return int(number)


def _configuration_matches(price_configuration, requested):
    if set(price_configuration) - {'quality', 'resolution', 'aspect_ratio'}:
        return False
    for key, value in price_configuration.items():
        if key in requested and str(requested[key]).lower() != str(value).lower():
            return False
        if key not in requested:
            return False
    return True


def _convert_amount(amount, source_currency, target_currency, *, at, rates):
    missing = []
    converted, fx = ProductionCostEngine()._fx(
        amount, source_currency, target_currency, rates, at.isoformat(), 7, missing,
        'visual asset price',
    )
    return converted, fx, missing[0] if missing else None


def _model_estimate(price, image_count, estimated_tokens_per_output=None):
    if price.method == ModelPricing.Method.FIXED_GENERATION:
        return Decimal(price.rate) * Decimal(image_count), None
    if price.method == ModelPricing.Method.FORMULA:
        quantities = {}
        missing = []
        components = price.formula_spec['components']
        component_keys = {component['quantity_key'] for component in components}
        supplied = estimated_tokens_per_output or {}
        unknown = set(supplied) - component_keys
        if unknown:
            return None, f'Token estimates do not match this provider formula: {", ".join(sorted(unknown))}.'
        for component in components:
            key = component['quantity_key']
            if key in IMAGE_COUNT_KEYS:
                quantities[key] = str(image_count)
            elif key in supplied:
                token_count = decimal_value(supplied[key], f'estimated_tokens_per_output.{key}', minimum=Decimal('0'))
                if token_count != token_count.to_integral_value():
                    return None, f'estimated_tokens_per_output.{key} must be a whole token count.'
                quantities[key] = str(token_count * image_count)
            elif component['per_attempt'] and not component['optional']:
                missing.append('provider_attempt_count')
            elif not component['optional']:
                missing.append(key)
        if missing:
            return None, f'Required provider usage is not derivable from image count: {", ".join(missing)}.'
        try:
            result = calculate_formula(price.formula_spec, quantities)
        except ValueError as exc:
            return None, f'The requested image quantity is outside this provider formula: {exc}'
        if result['total'] is None:
            return None, 'The provider formula requires usage data unavailable from these asset specifications.'
        return result['total'], None
    if price.method in (ModelPricing.Method.CREDITS_GENERATION, ModelPricing.Method.CREDITS_SECOND):
        return None, 'The provider price is in credits and no applicable credit-package conversion is selected.'
    return None, f'Automatic image costing does not support the {price.method} pricing method.'


def _tool_estimate(price, image_count):
    if price.cost_type == ProductionToolPricing.CostType.SUBSCRIPTION:
        if Decimal(price.rate) == 0:
            return Decimal('0'), None
        return None, 'A subscription access price is not a per-image usage price.'
    if price.method == ProductionToolPricing.Method.PER_UNIT:
        return Decimal(price.rate) * Decimal(image_count), None
    if price.method == ProductionToolPricing.Method.PER_1000_UNITS:
        return Decimal(price.rate) * Decimal(image_count) / Decimal('1000'), None
    if price.method == ProductionToolPricing.Method.FIXED_PROJECT:
        return Decimal(price.rate), None
    return None, f'Automatic asset costing does not support the {price.method} pricing method.'


def _result_row(*, entity_type, entity, provider, offering, route, price, image_count,
                configuration, at, rates, estimated_tokens_per_output=None):
    if entity_type == 'model':
        estimate, reason = _model_estimate(price, image_count, estimated_tokens_per_output) if price else (
            None, 'No effective price is recorded for this model and access route.')
        pricing = _pricing_snapshot(price) if price else None
        service_name = f'{entity.name} {entity.version}'
        pricing_method = price.method if price else 'unavailable'
        unit = price.unit if price else None
        record_id = str(price.pk) if price else None
        verification = price.verification_status if price else 'not_available'
        evidence = _evidence(price) if price else []
        price_configuration = price.configuration if price else configuration
        if price and not _configuration_matches(price.configuration, configuration):
            estimate = None
            reason = 'This price does not apply to the requested image quality, resolution, or aspect ratio.'
    else:
        estimate, reason = _tool_estimate(price, image_count) if price else (
            None, 'No effective price is recorded for this service.')
        pricing = _tool_price_snapshot(price) if price else None
        service_name = entity.name
        pricing_method = price.method if price else 'unavailable'
        unit = price.unit if price else None
        record_id = str(price.pk) if price else None
        verification = price.verification_status if price else 'not_available'
        evidence = _evidence(price) if price else []
        price_configuration = configuration

    estimate_output = None
    fx = None
    if estimate is not None:
        if price.currency == 'CRD':
            reason = 'The provider price is in credits and no applicable credit-package conversion is selected.'
        else:
            estimate_output, fx, conversion_error = _convert_amount(
                estimate, price.currency, configuration['output_currency'], at=at, rates=rates)
            if conversion_error:
                reason = conversion_error

    selection = {
        'entity_type': entity_type,
        'entity_id': str(entity.pk),
        'provider_id': str(provider.pk),
        'offering_id': str(offering.pk) if offering else None,
        'label': f'{provider.name} · {service_name}',
    }
    if entity_type == 'model':
        selection.update({
            'access_route_id': str(route.pk) if route else None,
            'configuration': {key: value for key, value in price_configuration.items()
                              if key in ('quality', 'resolution', 'aspect_ratio')},
        })
        if route and route.subscription_plan_id and route.subscription_plan.is_effective(at):
            selection['subscription_plan_id'] = str(route.subscription_plan_id)
    if record_id:
        selection['pricing_record_id'] = record_id

    subscription_plan = pricing.get('subscription_plan') if pricing else None
    if entity_type == 'model' and route and route.subscription_plan_id and route.subscription_plan.is_effective(at):
        plan = route.subscription_plan
        subscription_plan = {
            'id': str(plan.pk),
            'name': plan.name,
            'period': plan.period,
            'subscription_price': str(plan.subscription_price),
            'currency': plan.currency,
            'included_quantity': str(plan.included_quantity) if plan.included_quantity is not None else None,
            'included_unit': plan.included_unit,
            'allowance_numeric': plan.included_quantity is not None,
        }
    formula_quantities = None
    formula_quantities_source = None
    if entity_type == 'model' and price and price.method == ModelPricing.Method.FORMULA and estimated_tokens_per_output:
        formula_quantities = {
            key: str(decimal_value(value, f'estimated_tokens_per_output.{key}', minimum=Decimal('0')) * image_count)
            for key, value in estimated_tokens_per_output.items()
        }
        formula_quantities_source = 'user_estimate'

    return {
        'id': f'{entity_type}:{entity.pk}:{record_id or "unpriced"}',
        **selection,
        'provider': provider.name,
        'offering_name': offering.name if offering else None,
        'service': service_name,
        'service_description': entity.description,
        'model': entity.name if entity_type == 'model' else None,
        'version': entity.version if entity_type == 'model' else None,
        'access_route': route.name if route else ('No separate route' if entity_type == 'tool' else None),
        'route_type': route.route_type if route else None,
        'route_pricing_method': route.pricing_method if route else None,
        'subscription_plan': subscription_plan,
        'quality': price_configuration.get('quality', configuration['quality']),
        'resolution': price_configuration.get('resolution', configuration['resolution']),
        'aspect_ratio': price_configuration.get('aspect_ratio', configuration['aspect_ratio']),
        'configuration': selection.get('configuration', {}),
        'pricing_method': pricing_method,
        'unit': unit,
        'unit_rate': str(price.rate) if price and price.rate is not None else None,
        'currency': price.currency if price else None,
        'estimated_total': (str(estimate_output.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                            if estimate_output is not None else None),
        'estimated_currency': configuration['output_currency'] if estimate_output is not None else None,
        'native_total': (str(estimate.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                         if estimate is not None else None),
        'native_currency': price.currency if estimate is not None else None,
        'status': 'priced' if estimate_output is not None else 'unavailable',
        'reason': reason,
        'verification_status': verification,
        'source_url': evidence[0]['source_url'] if evidence else None,
        'evidence': evidence,
        'pricing': pricing,
        'formula_quantities': formula_quantities,
        'formula_quantities_source': formula_quantities_source,
        'fx': fx,
        'image_count': image_count,
        'as_of': at.isoformat(),
    }


def compare_visual_asset_options(*, quantity, variations=0, sourcing_method='ai_generated',
                                quality='standard', resolution='1024x1024', aspect_ratio='1:1',
                                output_currency='USD', estimated_tokens_per_output=None, at=None):
    """Estimate each current compatible catalogue price for the requested image outputs."""
    at = at or timezone.now()
    quantity = _whole_quantity(quantity, 'quantity', minimum=1)
    variations = _whole_quantity(variations, 'variations')
    image_count = quantity + variations
    if image_count > MAX_IMAGES:
        raise ValueError(f'Total image quantity must not exceed {MAX_IMAGES}.')
    if sourcing_method not in ('ai_generated', 'stock', 'custom_design'):
        raise ValueError('Provider comparison is only available for generated, stock, or custom-designed assets.')
    if estimated_tokens_per_output is not None and not isinstance(estimated_tokens_per_output, dict):
        raise ValueError('estimated_tokens_per_output must be an object of per-output token estimates.')
    estimated_tokens_per_output = estimated_tokens_per_output or {}
    allowed_token_keys = {'text_input_tokens', 'image_input_tokens', 'image_output_tokens'}
    if set(estimated_tokens_per_output) - allowed_token_keys:
        raise ValueError('estimated_tokens_per_output contains an unsupported token quantity.')
    for key, value in estimated_tokens_per_output.items():
        token_count = decimal_value(value, f'estimated_tokens_per_output.{key}', minimum=Decimal('0'))
        if token_count != token_count.to_integral_value() or token_count > MAX_TOKENS_PER_OUTPUT:
            raise ValueError(f'estimated_tokens_per_output.{key} must be a whole token count no greater than {MAX_TOKENS_PER_OUTPUT}.')
    if not isinstance(output_currency, str) or len(output_currency) != 3 or not output_currency.isalpha() or output_currency != output_currency.upper():
        raise ValueError('output_currency must be a three-letter uppercase currency code.')
    requested = {'quality': quality, 'resolution': resolution, 'aspect_ratio': aspect_ratio,
                 'output_currency': output_currency}
    for key in ('quality', 'resolution', 'aspect_ratio'):
        if not isinstance(requested[key], str) or not requested[key].strip() or len(requested[key]) > 40:
            raise ValueError(f'{key} must be non-empty text of at most 40 characters.')
        requested[key] = requested[key].strip()

    workflow = Workflow.objects.filter(slug=IMAGE_WORKFLOW, is_active=True).first()
    if workflow is None:
        return {'options': [], 'image_count': image_count, 'output_currency': output_currency,
                'as_of': at.isoformat(), 'warning': 'Image-generation workflow is not configured.'}
    specialty = Specialty.objects.filter(slug=IMAGE_SPECIALTY, is_active=True).first()
    if specialty is None:
        return {'options': [], 'image_count': image_count, 'output_currency': output_currency,
                'as_of': at.isoformat(), 'warning': 'Image-visual-asset specialty is not configured.'}

    rates = [{
        'id': str(rate.pk), 'base_currency': rate.base_currency, 'quote_currency': rate.quote_currency,
        'rate': str(rate.rate), 'effective_at': rate.effective_at.isoformat(),
        'verification_status': rate.verification_status,
    } for rate in get_exchange_rates(at=at)]
    options = []
    if sourcing_method == 'ai_generated':
        models = VideoModel.objects.filter(status=VideoModel.Status.ACTIVE,
            provider__status=Provider.Status.ACTIVE, offerings__is_active=True,
            offerings__specialties=specialty).select_related('provider').distinct().order_by(
                'provider__name', 'name', 'version')
        for model in models:
            if IMAGE_STAGE not in model.production_stages or 'talking_flyer' not in model.calculator_types or not model.workflows.filter(pk=workflow.pk).exists():
                continue
            routes = list(AccessRoute.objects.filter(video_models=model, is_active=True,
                offering__is_active=True, offering__provider__status=Provider.Status.ACTIVE,
                offering__specialties=specialty).select_related('offering', 'subscription_plan').order_by('name'))
            for route in routes:
                prices = list(_effective(ModelPricing.objects.filter(video_model=model,
                    access_route=route).filter(Q(workflow=workflow) | Q(workflow__isnull=True)), at).order_by(
                        'effective_from', 'pk'))
                if not prices:
                    options.append(_result_row(entity_type='model', entity=model,
                        provider=model.provider, offering=route.offering, route=route, price=None,
                        image_count=image_count, configuration=requested, at=at, rates=rates,
                        estimated_tokens_per_output=estimated_tokens_per_output))
                    continue
                for price in prices:
                    options.append(_result_row(entity_type='model', entity=model,
                        provider=model.provider, offering=route.offering, route=route, price=price,
                        image_count=image_count, configuration=requested, at=at, rates=rates,
                        estimated_tokens_per_output=estimated_tokens_per_output))
            if not routes:
                offering = model.offerings.filter(is_active=True, specialties=specialty,
                    provider__status=Provider.Status.ACTIVE).order_by('name').first()
                if offering:
                    prices = list(_effective(ModelPricing.objects.filter(video_model=model,
                        access_route__isnull=True).filter(
                            Q(workflow=workflow) | Q(workflow__isnull=True)), at).order_by(
                                'effective_from', 'pk'))
                    if prices:
                        for price in prices:
                            options.append(_result_row(entity_type='model', entity=model,
                                provider=model.provider, offering=offering, route=None, price=price,
                                image_count=image_count, configuration=requested, at=at, rates=rates,
                                estimated_tokens_per_output=estimated_tokens_per_output))
                    else:
                        options.append(_result_row(entity_type='model', entity=model,
                            provider=model.provider, offering=offering, route=None, price=None,
                            image_count=image_count, configuration=requested, at=at, rates=rates,
                            estimated_tokens_per_output=estimated_tokens_per_output))
    if sourcing_method in ('ai_generated', 'stock', 'custom_design'):
        activities = {
            'ai_generated': ['image_generation'],
            'stock': ['stock_assets'],
            'custom_design': ['custom_design', 'visual_assets'],
        }[sourcing_method]
        tools = ProductionTool.objects.filter(is_active=True, provider__status=Provider.Status.ACTIVE,
            offering__is_active=True).select_related('provider', 'offering').order_by('provider__name', 'name')
        for tool in tools:
            if (IMAGE_STAGE not in tool.production_stages or 'talking_flyer' not in tool.calculator_types or
                    not any(activity in tool.activities for activity in activities)):
                continue
            prices = list(_effective(ProductionToolPricing.objects.filter(tool=tool), at).order_by(
                'cost_type', '-effective_from'))
            if not prices:
                options.append(_result_row(entity_type='tool', entity=tool, provider=tool.provider,
                    offering=tool.offering, route=None, price=None, image_count=image_count,
                    configuration=requested, at=at, rates=rates))
                continue
            for price in prices:
                options.append(_result_row(entity_type='tool', entity=tool, provider=tool.provider,
                    offering=tool.offering, route=None, price=price, image_count=image_count,
                    configuration=requested, at=at, rates=rates))
    return {'options': options, 'image_count': image_count, 'output_currency': output_currency,
            'as_of': at.isoformat()}
