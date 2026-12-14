import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import urlencode
from django.views import View

from apps.calculators.models import TalkingFlyerProductionRequirements
from apps.pricing.models import CostEstimate, ModelPricing, OperationPricing, ProductionTool, ProductionToolPricing, SubscriptionPlan
from apps.pricing.services import (
    ESTIMATE_INPUT_SEMANTICS,
    _effective, _tool_price_snapshot, estimate_production_cost, get_exchange_rates, get_model_pricing_records,
    get_test_interface_data, parse_datetime, serialize_exchange_rate,
    serialize_model_pricing,
)
from apps.pricing.image_pricing import compare_visual_asset_options
from apps.video_registry.models import Specialty, VideoModel
from apps.workspace.models import Project


class ModelPricingListView(View):
    def get(self, request):
        unknown = set(request.GET) - {'video_model_id', 'workflow', 'access_route', 'as_of'}
        if unknown:
            return JsonResponse({'error': f'Unsupported filter: {sorted(unknown)[0]}.'}, status=400)
        try:
            at = parse_datetime(request.GET.get('as_of'))
            records = get_model_pricing_records(video_model_id=request.GET.get('video_model_id'), workflow_slug=request.GET.get('workflow'), access_route_id=request.GET.get('access_route'), at=at)
        except (ValueError, TypeError) as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse({'as_of': at.isoformat(), 'results': [serialize_model_pricing(item) for item in records]})


class ModelPricingDetailView(View):
    def get(self, request, video_model_id):
        unknown = set(request.GET) - {'workflow', 'access_route', 'as_of'}
        if unknown:
            return JsonResponse({'error': f'Unsupported filter: {sorted(unknown)[0]}.'}, status=400)
        try:
            at = parse_datetime(request.GET.get('as_of'))
            VideoModel.objects.get(pk=video_model_id)
            records = get_model_pricing_records(video_model_id=video_model_id, workflow_slug=request.GET.get('workflow'), access_route_id=request.GET.get('access_route'), at=at)
        except VideoModel.DoesNotExist:
            return JsonResponse({'error': 'Registered model version not found.'}, status=404)
        except (ValueError, TypeError) as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse({'video_model_id': str(video_model_id), 'as_of': at.isoformat(), 'results': [serialize_model_pricing(item) for item in records]})


class ExchangeRateListView(View):
    def get(self, request):
        if set(request.GET) - {'as_of'}:
            return JsonResponse({'error': 'Only the as_of filter is supported.'}, status=400)
        try:
            at = parse_datetime(request.GET.get('as_of'))
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse({'as_of': at.isoformat(), 'convention': 'rate is quote-currency units for one base-currency unit', 'results': [serialize_exchange_rate(item) for item in get_exchange_rates(at=at)]})


class OperationPricingListView(View):
    def get(self, request):
        if set(request.GET) - {'operation_key', 'as_of'}:
            return JsonResponse({'error': 'Unsupported operation pricing filter.'}, status=400)
        try:
            at = parse_datetime(request.GET.get('as_of'))
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        queryset = OperationPricing.objects.filter(is_active=True, effective_from__lte=at).filter(
            Q(effective_until__isnull=True) | Q(effective_until__gt=at)).select_related('provider')
        if request.GET.get('operation_key'):
            queryset = queryset.filter(operation_key=request.GET['operation_key'])
        results = [{'id': str(item.pk), 'operation_key': item.operation_key, 'label': item.label,
                    'provider': item.provider.name if item.provider else None,
                    'provider_id': str(item.provider_id) if item.provider_id else None, 'method': item.method,
                    'rate': str(item.rate), 'unit': item.unit, 'currency': item.currency,
                    'effective_from': item.effective_from.isoformat(), 'effective_until': item.effective_until.isoformat() if item.effective_until else None,
                    'failed_attempt_billing': item.failed_attempt_billing, 'verification_status': item.verification_status,
                    'record_kind': item.record_kind, 'promotion_label': item.promotion_label,
                    'source_url': item.source_url, 'evidence_description': item.evidence_description}
                   for item in queryset.order_by('operation_key', 'provider__name', '-effective_from')]
        return JsonResponse({'as_of': at.isoformat(), 'results': results})


class SubscriptionPlanListView(View):
    def get(self, request):
        if set(request.GET) - {'provider_id', 'as_of'}:
            return JsonResponse({'error': 'Unsupported subscription plan filter.'}, status=400)
        try:
            at = parse_datetime(request.GET.get('as_of'))
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        queryset = SubscriptionPlan.objects.filter(is_active=True, effective_from__lte=at).filter(
            Q(effective_until__isnull=True) | Q(effective_until__gt=at)).select_related('provider')
        if request.GET.get('provider_id'):
            queryset = queryset.filter(provider_id=request.GET['provider_id'])
        results = [{'id': str(item.pk), 'provider': item.provider.name, 'provider_id': str(item.provider_id),
                    'name': item.name, 'period': item.period, 'period_days': item.period_days,
                    'subscription_price': str(item.subscription_price), 'currency': item.currency,
                    'included_credits': str(item.included_credits),
                    'additional_credit_quantity': str(item.additional_credit_quantity) if item.additional_credit_quantity is not None else None,
                    'additional_credit_price': str(item.additional_credit_price) if item.additional_credit_price is not None else None,
                    'terms': item.terms, 'record_kind': item.record_kind,
                    'promotion_label': item.promotion_label, 'verification_status': item.verification_status}
                   for item in queryset.order_by('provider__name', 'name')]
        return JsonResponse({'as_of': at.isoformat(), 'results': results})


class StageCatalogueView(View):
    """Return active, stage-mapped catalogue options, including records without prices."""
    def get(self, request):
        from apps.pricing.production_workflow import STAGE_IDS, STAGE_NAMES
        if set(request.GET) != {'calculator_type', 'stage_id'}:
            return JsonResponse({'error': 'calculator_type and stage_id are required.'}, status=400)
        calculator_type, stage_id = request.GET['calculator_type'], request.GET['stage_id']
        if calculator_type not in {'talking_flyer', 'video_generation'}:
            return JsonResponse({'error': 'Unsupported calculator_type.'}, status=400)
        if stage_id not in STAGE_IDS:
            return JsonResponse({'error': 'Unsupported production stage.'}, status=400)
        at = timezone.now()
        is_applicable = stage_id != 'project_cost_assumptions'
        tools = []
        tool_rows = ProductionTool.objects.filter(is_active=True, provider__status='active').select_related(
            'provider', 'offering').prefetch_related('offering__specialties')
        for tool in tool_rows:
            if stage_id not in tool.production_stages or calculator_type not in tool.calculator_types:
                continue
            prices = _effective(ProductionToolPricing.objects.filter(tool=tool).select_related('subscription_plan'), at)
            tools.append({'id': str(tool.pk), 'name': tool.name, 'provider': tool.provider.name,
                'provider_id': str(tool.provider_id), 'offering_id': str(tool.offering_id) if tool.offering_id else None,
                'offering_name': tool.offering.name if tool.offering_id else None,
                'specialties': list(tool.offering.specialties.filter(is_active=True).values_list('slug', flat=True)) if tool.offering_id else [],
                'activities': tool.activities, 'production_stages': tool.production_stages,
                'calculator_types': tool.calculator_types,
                'pricing_status': ('missing' if not prices else
                    'verified' if all(price.verification_status == 'officially_documented' for price in prices) else 'partially_verified'),
                'verification_status': ('officially_documented' if prices and all(
                    price.verification_status == 'officially_documented' for price in prices) else
                    'partially_verified' if prices else 'unverified'),
                'pricing': [_tool_price_snapshot(price) for price in prices]})
        models = []
        model_rows = VideoModel.objects.filter(status=VideoModel.Status.ACTIVE, provider__status='active').select_related(
            'provider').prefetch_related('workflows', 'offerings__access_routes')
        for model in model_rows:
            if stage_id not in model.production_stages or calculator_type not in model.calculator_types:
                continue
            prices = _effective(ModelPricing.objects.filter(video_model=model), at)
            models.append({'id': str(model.pk), 'name': model.name, 'version': model.version,
                'provider': model.provider.name, 'provider_slug': model.provider.slug, 'slug': model.slug,
                'verification_status': model.verification_status, 'production_stages': model.production_stages,
                'calculator_types': model.calculator_types,
                'workflows': [{'slug': workflow.slug, 'name': workflow.name} for workflow in model.workflows.filter(is_active=True)],
                'routes': [{'id': str(route.pk), 'name': route.name, 'offering': route.offering.name,
                    'provider': route.offering.provider.name, 'provider_id': str(route.offering.provider_id),
                    'offering_id': str(route.offering_id),
                    'specialties': list(route.offering.specialties.filter(is_active=True).values_list('slug', flat=True)),
                    'route_type': route.route_type,
                    'pricing_method': route.pricing_method,
                    'subscription_plan': ({'id': str(route.subscription_plan_id), 'name': route.subscription_plan.name,
                        'period': route.subscription_plan.period, 'subscription_price': str(route.subscription_plan.subscription_price),
                        'currency': route.subscription_plan.currency,
                        'included_quantity': str(route.subscription_plan.included_quantity) if route.subscription_plan.included_quantity is not None else None,
                        'included_unit': route.subscription_plan.included_unit or None,
                        'allowance_numeric': route.subscription_plan.included_quantity is not None}
                        if route.subscription_plan_id and route.subscription_plan.is_effective(at) else None)}
                    for route in model.access_routes.filter(is_active=True,
                    offering__is_active=True, offering__provider__status='active').select_related(
                        'offering__provider', 'subscription_plan')],
                'provider_id': str(model.provider_id),
                'pricing_status': ('missing' if not prices else
                    'verified' if model.verification_status == VideoModel.Verification.VERIFIED and all(
                        price.verification_status == 'officially_documented' for price in prices) else 'partially_verified'),
                'pricing': [serialize_model_pricing(price) for price in prices]})
        return JsonResponse({'calculator_type': calculator_type, 'stage_id': stage_id,
            'stage_name': STAGE_NAMES[stage_id], 'as_of': at.isoformat(), 'tools': tools, 'models': models,
            'is_applicable': is_applicable,
            'coverage_status': 'not_applicable' if not is_applicable else 'configured' if tools or models else 'missing'})


class ImageAssetComparisonView(View):
   """Return server-calculated, effective catalogue prices for requested image outputs."""

   def post(self, request):
       try:
           data = json.loads(request.body.decode('utf-8'), parse_float=Decimal)
       except (json.JSONDecodeError, UnicodeDecodeError):
           return JsonResponse({'error': 'Invalid image-asset comparison request.'}, status=400)
       allowed = {'quantity', 'variations', 'sourcing_method', 'quality', 'resolution',
                  'aspect_ratio', 'output_currency', 'estimated_tokens_per_output'}
       if not isinstance(data, dict) or set(data) - allowed or 'quantity' not in data:
           return JsonResponse({'error': 'Provide quantity and only supported image-asset comparison fields.'}, status=400)
       try:
           result = compare_visual_asset_options(**data)
       except (TypeError, ValueError) as exc:
           return JsonResponse({'error': str(exc)}, status=400)
       return JsonResponse(result)


class ScriptWritingComparisonView(View):
    """Compare every active script model/route using server-owned catalogue rates."""

    def post(self, request):
        try:
            data = json.loads(request.body.decode('utf-8'), parse_float=Decimal, parse_int=int)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)
        if not isinstance(data, dict) or set(data) - {
                'script', 'requested_changes', 'production_requirements', 'revision_rounds'}:
            return JsonResponse({'error': 'Script comparison requires supported script and production inputs.'}, status=400)
        script = data.get('script', '')
        changes = data.get('requested_changes', '')
        requirements = data.get('production_requirements', {})
        rounds = data.get('revision_rounds', 0)
        allowed_requirement_groups = {'characters', 'scenes', 'voices', 'assets', 'audio'}
        if not isinstance(script, str) or len(script) > 50000:
            return JsonResponse({'error': 'script must be text of at most 50,000 characters.'}, status=400)
        if not isinstance(changes, str) or len(changes) > 4000:
            return JsonResponse({'error': 'requested_changes must be text of at most 4,000 characters.'}, status=400)
        if (not isinstance(requirements, dict) or len(requirements) > 5 or
                set(requirements) - allowed_requirement_groups):
            return JsonResponse({'error': 'production_requirements must contain supported requirement lists.'}, status=400)
        if any(not isinstance(value, list) or len(value) > 100 for value in requirements.values()):
            return JsonResponse({'error': 'Each production requirement must be a list of no more than 100 items.'}, status=400)
        if isinstance(rounds, bool) or not isinstance(rounds, int) or not 0 <= rounds <= 100:
            return JsonResponse({'error': 'revision_rounds must be a whole number from 0 to 100.'}, status=400)
        try:
            from apps.pricing.scriptwriting import compare_scriptwriting_options
            result = compare_scriptwriting_options(script=script, requested_changes=changes,
                production_requirements=requirements, revision_rounds=rounds)
        except (ValueError, TypeError) as exc:
            return JsonResponse({'error': str(exc)}, status=400)
        return JsonResponse(result)


class CostEstimateView(View):
    def post(self, request):
        try:
            payload = json.loads(request.body.decode('utf-8'), parse_float=Decimal, parse_int=int)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({'error': 'JSON body must be an object.'}, status=400)
        if 'owner_id' in payload:
            return JsonResponse({'error': 'Estimate owner comes from the authenticated session.'}, status=400)
        project_id = payload.get('project_id')
        project = None
        if project_id:
            if not request.user.is_authenticated:
                return JsonResponse({'error': 'Sign in before saving an estimate.'}, status=401)
            try:
                project = request.user.video_projects.filter(pk=project_id).first()
            except (ValueError, TypeError, ValidationError):
                project = None
            if project is None:
                return JsonResponse({'error': 'not_found'}, status=404)
            if project.status != Project.Status.ACTIVE:
                return JsonResponse({'error': 'Restore this project before saving a new estimate.'}, status=400)
        requirements_record = None
        if payload.get('calculator_type') == CostEstimate.CalculatorType.TALKING_FLYER and request.session.session_key:
            requirements = TalkingFlyerProductionRequirements.objects.filter(session_key=request.session.session_key)
            if request.user.is_authenticated:
                requirements = requirements.filter(Q(owner=request.user) | Q(owner__isnull=True))
            else:
                requirements = requirements.filter(owner__isnull=True)
            requirements_record = requirements.first()
        try:
            result, estimate = estimate_production_cost(
                payload,
                save_snapshot=project is not None,
                owner=request.user if project else None,
                project=project,
                talking_flyer_requirements=requirements_record,
                requirements_owner=request.user if request.user.is_authenticated else None,
            )
        except (ValueError, TypeError, KeyError, ValidationError) as exc:
            message = exc.messages if isinstance(exc, ValidationError) else str(exc)
            return JsonResponse({'error': message}, status=400)
        response = {'input_semantics': ESTIMATE_INPUT_SEMANTICS, **result}
        if estimate:
            response['estimate_id'] = str(estimate.pk)
        return JsonResponse(response,
                            status=200 if result['status'] == 'complete' else 422)


class CostEstimateDetailView(View):
    def get(self, request, estimate_id):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'authentication_required'}, status=401)
        estimate = CostEstimate.objects.filter(owner=request.user, project__owner=request.user, pk=estimate_id).select_related('project').first()
        if estimate is None:
            return JsonResponse({'error': 'not_found'}, status=404)
        return JsonResponse({'estimate_id': str(estimate.pk), 'created_at': estimate.created_at.isoformat(),
                             'calculator_type': estimate.calculator_type,
                             'input_semantics': ESTIMATE_INPUT_SEMANTICS,
                             'input_snapshot': estimate.inputs, 'result_snapshot': estimate.result})


class PricingTestInterfaceView(View):
    def get(self, request):
        context = get_test_interface_data()
        context.update({
            'workspace_projects': request.user.video_projects.filter(status=Project.Status.ACTIVE).order_by('name')
            if request.user.is_authenticated else [],
            'resume_estimate': request.GET.get('resume') == '1',
        })
        return render(request, 'pricing/cost_test.html', context)


class VideoGenerationCalculatorView(PricingTestInterfaceView):
    def get(self, request):
        context = get_test_interface_data()
        context.update({
            'workspace_projects': request.user.video_projects.filter(status=Project.Status.ACTIVE).order_by('name')
            if request.user.is_authenticated else [],
            'resume_estimate': request.GET.get('resume') == '1',
            'video_generation_mode': True,
            'specialties': Specialty.objects.filter(is_active=True).order_by('display_order', 'name'),
            'source_estimate': None,
            'starting_inputs': None,
        })
        source_id = request.GET.get('from')
        if source_id:
            if not request.user.is_authenticated:
                next_url = f'{request.path}?from={source_id}'
                return redirect(f'/accounts/login/?{urlencode({"next": next_url})}')
            source = CostEstimate.objects.filter(pk=source_id, owner=request.user,
                calculator_type=CostEstimate.CalculatorType.VIDEO_GENERATION).first()
            if source is None:
                from django.http import Http404
                raise Http404
            context['source_estimate'] = source
            context['starting_inputs'] = source.inputs
            context['resume_estimate'] = True
        return render(request, 'pricing/cost_test.html', context)
