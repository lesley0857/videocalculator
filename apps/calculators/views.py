import json
import logging
from decimal import Decimal
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils import timezone

from apps.calculators.services.narration import (
    SPEED_PRESET_META,
    SPEED_PRESETS,
    calculate_narration,
)
from apps.calculators.services.clip_planning import (
    DEFAULT_STANDARD_DURATIONS,
    MIN_CLIP_DURATION,
    MAX_CLIP_DURATION,
)
from apps.calculators.engines.clip_planning import UniversalClipPlanningEngine
from apps.pricing.models import ProductionOverheadPricing
from apps.pricing.services import get_test_interface_data
from apps.video_registry.models import Specialty
from apps.pricing.models import CostEstimate
from apps.pricing.services import estimate_production_cost, prepare_estimate_inputs
from apps.workspace.models import Project
from apps.workspace.services import create_project
from apps.calculators.models import (TalkingFlyerProductionRequirements, FlyerAudioRequirement,
    FlyerVisualAsset, FlyerVoice)
from apps.pricing.models import ProductionTool
from apps.video_registry.models import AccessRoute, ProviderOffering, VideoModel
from apps.calculators.services.production_requirements import save_breakdown

logger = logging.getLogger(__name__)


class TalkingFlyerRequirementsApiView(View):
    """Persist the explicitly user-entered production breakdown for this draft."""
    modules = {'characters', 'scenes', 'voices', 'assets', 'audio'}

    def _record(self, request):
        if not request.session.session_key:
            request.session.create()
        query = TalkingFlyerProductionRequirements.objects.filter(session_key=request.session.session_key)
        if request.user.is_authenticated:
            query = query.filter(Q(owner=request.user) | Q(owner__isnull=True))
        else:
            query = query.filter(owner__isnull=True)
        record = query.first()
        if record is None:
            record = TalkingFlyerProductionRequirements.objects.create(
                owner=request.user if request.user.is_authenticated else None,
                session_key=request.session.session_key,
            )
        elif request.user.is_authenticated and record.owner_id is None:
            record.owner = request.user
            record.save(update_fields=('owner', 'updated_at'))
        return record

    def get(self, request, *args, **kwargs):
        record = self._record(request)
        return JsonResponse({'breakdown': {**record.breakdown, 'confirmed': record.confirmed},
            'catalogue_selections': record.catalogue_selections})

    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid production breakdown.'}, status=400)
        if not isinstance(data, dict) or set(data) - (self.modules | {'confirmed', 'catalogue_selections'}) or any(
            not isinstance(data.get(module, []), list) for module in self.modules
        ):
            return JsonResponse({'error': 'Production breakdown must contain valid record lists.'}, status=400)
        record = self._record(request)
        # Keep a portable snapshot in the estimate input while relational records are edited in this stage.
        try:
            save_breakdown(record, data)
            if 'catalogue_selections' in data:
                record.catalogue_selections = self._validated_selections(record, data['catalogue_selections'])
                record.save(update_fields=('catalogue_selections', 'updated_at'))
        except ValidationError as exc:
            return JsonResponse({'error': '; '.join(exc.messages)}, status=400)
        return JsonResponse({'success': True, 'breakdown': {**record.breakdown, 'confirmed': record.confirmed},
            'catalogue_selections': record.catalogue_selections})

    @staticmethod
    def _validated_selections(record, selections):
        from apps.video_registry.services import validate_catalogue_selection
        at = timezone.now()
        if not isinstance(selections, dict) or len(selections) > 500:
            raise ValidationError('Catalogue selections must be an object with at most 500 items.')
        allowed = {'assets': (FlyerVisualAsset, 'image_visual_assets', 'image-visual-asset-creation'),
            'voices': (FlyerVoice, 'voice_audio_production', 'voice-narration'),
            'audio': (FlyerAudioRequirement, 'voice_audio_production', 'music-sound-effects')}
        clean = {}
        for key, value in selections.items():
            try:
                kind, item_id = key.split(':', 1)
                model, stage, specialty_slug = allowed[kind]
                item = model.objects.get(pk=item_id, requirements=record)
            except (ValueError, KeyError, FlyerVisualAsset.DoesNotExist, FlyerVoice.DoesNotExist,
                    FlyerAudioRequirement.DoesNotExist):
                raise ValidationError('A catalogue selection references an item outside this production breakdown.')
            if not isinstance(value, dict) or set(value) - {'entity_type', 'entity_id', 'provider_id', 'offering_id', 'access_route_id', 'subscription_plan_id', 'pricing_record_id', 'configuration', 'assumptions', 'label'}:
                raise ValidationError('Invalid catalogue selection fields.')
            configuration = value.get('configuration', {})
            if (not isinstance(configuration, dict) or set(configuration) - {'quality', 'resolution', 'aspect_ratio'} or
                    any(not isinstance(item, (str, int, bool)) for item in configuration.values())):
                raise ValidationError('Image configuration must contain supported quality, resolution, or aspect-ratio values.')

            entity_type, entity_id = value.get('entity_type'), value.get('entity_id')
            provider_id, offering_id = value.get('provider_id'), value.get('offering_id')
            route_id, plan_id = value.get('access_route_id'), value.get('subscription_plan_id')
            try:
                if entity_type == 'tool':
                    tool = ProductionTool.objects.select_related('provider', 'offering').get(pk=entity_id,
                        is_active=True, provider__status='active')
                    if stage not in tool.production_stages or 'talking_flyer' not in tool.calculator_types:
                        raise ValueError('Tool is not mapped to the selected operation.')
                    if str(tool.provider_id) != str(provider_id) or str(tool.offering_id or '') != str(offering_id or ''):
                        raise ValueError('Tool provider or offering does not match.')
                    validate_catalogue_selection(specialty_slug=specialty_slug,
                        provider_id=provider_id, offering_id=offering_id)
                    if route_id or plan_id:
                        raise ValueError('This production tool does not use a model access route or plan selector.')
                    clean[key] = {'entity_type': 'tool', 'entity_id': str(tool.pk),
                        'provider_id': str(tool.provider_id), 'offering_id': str(tool.offering_id) if tool.offering_id else None,
                        'label': f'{tool.provider.name} · {tool.name}'}
                    if value.get('pricing_record_id'):
                        from apps.pricing.models import ProductionToolPricing
                        if not ProductionToolPricing.objects.filter(pk=value['pricing_record_id'], tool=tool,
                                is_active=True, effective_from__lte=at).filter(
                                    Q(effective_until__isnull=True) | Q(effective_until__gt=at)).exists():
                            raise ValueError('Selected production-tool price does not apply to the selected tool.')
                        clean[key]['pricing_record_id'] = str(value['pricing_record_id'])
                elif entity_type == 'model':
                    model_obj = VideoModel.objects.select_related('provider').get(pk=entity_id,
                        status=VideoModel.Status.ACTIVE, provider__status='active')
                    if stage not in model_obj.production_stages or 'talking_flyer' not in model_obj.calculator_types:
                        raise ValueError('Model is not mapped to the selected operation.')
                    route = AccessRoute.objects.filter(pk=route_id, is_active=True).first() if route_id else None
                    validate_catalogue_selection(specialty_slug=specialty_slug,
                        provider_id=provider_id, offering_id=offering_id,
                        route_id=route_id, plan_id=plan_id, model=model_obj)
                    if route and offering_id and str(route.offering_id) != str(offering_id):
                        raise ValueError('Access route does not match the selected offering.')
                    clean[key] = {'entity_type': 'model', 'entity_id': str(model_obj.pk),
                        'provider_id': str(provider_id), 'offering_id': str(offering_id) if offering_id else None,
                        'access_route_id': str(route_id) if route_id else None,
                        'subscription_plan_id': str(plan_id) if plan_id else None,
                        'label': f'{model_obj.provider.name} · {model_obj.name} {model_obj.version}'}
                    if configuration:
                        clean[key]['configuration'] = configuration
                    if value.get('pricing_record_id'):
                        from apps.pricing.models import ModelPricing
                        pricing_query = ModelPricing.objects.filter(pk=value['pricing_record_id'],
                            video_model=model_obj, access_route_id=route_id or None,
                            is_active=True, effective_from__lte=at).filter(
                                Q(effective_until__isnull=True) | Q(effective_until__gt=at))
                        if stage == 'image_visual_assets':
                            pricing_query = pricing_query.filter(
                                Q(workflow__slug='image-generation') | Q(workflow__isnull=True),
                                configuration=configuration)
                        if not pricing_query.exists():
                            raise ValueError('Selected model price does not apply to the selected model and route.')
                        clean[key]['pricing_record_id'] = str(value['pricing_record_id'])
                else:
                    raise ValueError('Choose a valid catalogue tool or model.')
                if 'assumptions' in value:
                    if not isinstance(value['assumptions'], dict):
                        raise ValueError('Item costing assumptions must be an object.')
                    clean[key]['assumptions'] = value['assumptions']
            except (ProductionTool.DoesNotExist, VideoModel.DoesNotExist, ValueError, TypeError) as exc:
                raise ValidationError(str(exc) or 'The selected catalogue combination is invalid.')
        return clean


class CalculatorPlaceholderView(View):
    """
    Placeholder endpoint for calculators index.
    """
    def get(self, request, *args, **kwargs):
        return render(request, 'calculators/index.html')


@method_decorator(ensure_csrf_cookie, name='dispatch')
class TalkingFlyerCalculatorView(View):
    def get(self, request, *args, **kwargs):
        data = get_test_interface_data()
        starting_inputs = None
        source_estimate = None
        source_id = request.GET.get('from')
        if source_id and request.user.is_authenticated:
            from apps.pricing.models import CostEstimate
            source_estimate = CostEstimate.objects.filter(pk=source_id, owner=request.user,
                calculator_type='talking_flyer').select_related('project').first()
            if source_estimate is None:
                from django.http import Http404
                raise Http404
            starting_inputs = source_estimate.inputs
        return render(request, 'calculators/talking_flyer.html', {
            'wpm_presets': (120, 135, 150, 165, 180),
            'default_wpm': 135, 'min_wpm': 60, 'max_wpm': 240,
            'standard_durations': DEFAULT_STANDARD_DURATIONS,
            'min_clip_duration': MIN_CLIP_DURATION, 'max_clip_duration': MAX_CLIP_DURATION,
            'specialties': Specialty.objects.filter(is_active=True).exclude(
                slug='scriptwriting-creative-development').order_by('display_order', 'name'),
            'catalogue_tools': data['tools'], 'overheads': data['overheads'],
            'overhead_categories': list(ProductionOverheadPricing.Category.choices),
            'currencies': data['currencies'],
            'authenticated': request.user.is_authenticated,
            'starting_inputs': starting_inputs,
            'source_estimate': source_estimate,
        })


class TalkingFlyerSavePrepareView(View):
    def post(self, request, *args, **kwargs):
        if len(request.body) > 1_000_000:
            return JsonResponse({'error': 'The estimate is too large to save.'}, status=413)
        try:
            payload = json.loads(request.body.decode('utf-8'), parse_float=Decimal, parse_int=int)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid estimate context.'}, status=400)
        if not isinstance(payload, dict) or payload.get('calculator_type') != 'talking_flyer':
            return JsonResponse({'error': 'Only a Talking Flyer estimate can be saved here.'}, status=400)
        requirements = payload.get('production_requirements', {})
        if not isinstance(requirements, dict) or set(requirements) - (TalkingFlyerRequirementsApiView.modules | {'confirmed', 'catalogue_selections'}):
            return JsonResponse({'error': 'Invalid production requirements.'}, status=400)
        if any(not isinstance(requirements.get(key, []), list) for key in TalkingFlyerRequirementsApiView.modules):
            return JsonResponse({'error': 'Production requirements must be record lists.'}, status=400)
        try:
            requirement_record = TalkingFlyerRequirementsApiView()._record(request)
            requirements = save_breakdown(requirement_record, requirements)
            if 'catalogue_selections' in payload.get('production_requirements', {}):
                requirement_record.catalogue_selections = TalkingFlyerRequirementsApiView._validated_selections(
                    requirement_record, payload['production_requirements']['catalogue_selections'])
                requirement_record.save(update_fields=('catalogue_selections', 'updated_at'))
            requirements['catalogue_selections'] = requirement_record.catalogue_selections
            requirements['confirmed'] = bool(payload.get('production_requirements', {}).get('confirmed', False))
            payload['production_requirements'] = requirements
        except ValidationError as exc:
            return JsonResponse({'error': '; '.join(exc.messages)}, status=400)
        if {'owner_id', 'project_id', 'resolved_snapshot'} & set(payload):
            return JsonResponse({'error': 'Estimate ownership and resolved prices are server controlled.'}, status=400)
        try:
            result, _ = estimate_production_cost(payload, save_snapshot=False,
                talking_flyer_requirements=requirement_record,
                requirements_owner=request.user if request.user.is_authenticated else None)
            resolved = prepare_estimate_inputs(payload, talking_flyer_requirements=requirement_record,
                requirements_owner=request.user if request.user.is_authenticated else None)
        except (ValueError, TypeError, KeyError, ValidationError) as exc:
            message = exc.messages if isinstance(exc, ValidationError) else str(exc)
            return JsonResponse({'error': message}, status=400)
        resolved_inputs = dict(payload)
        resolved_inputs['calculator_type'] = CostEstimate.CalculatorType.TALKING_FLYER
        resolved_inputs['resolved_snapshot'] = resolved
        request.session['pending_talking_flyer_inputs'] = {
            'inputs': json.loads(json.dumps(resolved_inputs, default=str)),
            'result': json.loads(json.dumps(result, default=str)),
        }
        request.session.modified = True
        next_url = '/calculators/talking-flyer/save/'
        if not request.user.is_authenticated:
            next_url = f'/accounts/login/?next={next_url}'
        return JsonResponse({'next_url': next_url})


@method_decorator(login_required, name='dispatch')
class TalkingFlyerSaveView(View):
    template_name = 'calculators/talking_flyer_save.html'

    def _context(self, request, *, error=''):
        pending = request.session.get('pending_talking_flyer_inputs')
        return {'projects': request.user.video_projects.filter(status=Project.Status.ACTIVE),
                'pending': pending is not None,
                'pending_result': pending.get('result') if pending else None,
                'error': error}

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, self._context(request))

    def post(self, request, *args, **kwargs):
        pending = request.session.get('pending_talking_flyer_inputs')
        if not pending or not isinstance(pending.get('inputs'), dict) or not isinstance(pending.get('result'), dict):
            return render(request, self.template_name, self._context(request, error='Your pending calculation expired. Return to the calculator and calculate it again.'))
        project_id = request.POST.get('project_id', '').strip()
        project_name = request.POST.get('project_name', '').strip()
        try:
            if project_id:
                project = request.user.video_projects.filter(pk=project_id, status=Project.Status.ACTIVE).first()
                if project is None:
                    raise ValueError('Choose one of your active projects.')
            elif project_name:
                project = create_project(request.user, name=project_name)
            else:
                raise ValueError('Choose an existing project or enter a name for a new project.')
            estimate = CostEstimate.objects.create(owner=request.user, project=project,
                calculator_type=CostEstimate.CalculatorType.TALKING_FLYER,
                inputs=pending['inputs'], result=pending['result'])
            requirement_record = TalkingFlyerProductionRequirements.objects.filter(
                session_key=request.session.session_key
            ).filter(Q(owner=request.user) | Q(owner__isnull=True)).first()
            if requirement_record:
                requirement_record.owner = request.user
                requirement_record.project = project
                requirement_record.estimate = estimate
                save_breakdown(requirement_record, pending['inputs'].get('production_requirements', {}))
                requirement_record.catalogue_selections = pending['inputs'].get('production_requirements', {}).get('catalogue_selections', requirement_record.catalogue_selections)
                requirement_record.save(update_fields=('owner', 'project', 'estimate', 'catalogue_selections', 'updated_at'))
        except (ValueError, TypeError, KeyError, ValidationError) as exc:
            message = '; '.join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            return render(request, self.template_name, self._context(request, error=message))
        request.session.pop('pending_talking_flyer_inputs', None)
        return redirect('workspace:estimate-detail', estimate_id=estimate.pk)


@method_decorator(ensure_csrf_cookie, name='dispatch')
class TalkingFlyerNarrationTestView(View):
    """
    Renders the interactive narration and speech timing test page
    for the Talking Flyer Calculator.
    """
    def get(self, request, *args, **kwargs):
        context = {
            'speed_presets': SPEED_PRESET_META,
            'default_wpm': SPEED_PRESETS['conversational'],
            'min_wpm': 60,
            'max_wpm': 240,
        }
        return render(request, 'calculators/narration_test.html', context)


class NarrationCalculateApiView(View):
    """
    JSON API endpoint for calculating narration metrics and speech duration.
    Accepts POST requests with text and wpm.
    """
    def post(self, request, *args, **kwargs):
        text = ""
        wpm = None

        content_type = request.content_type or ""
        if "application/json" in content_type:
            try:
                payload = json.loads(request.body.decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return JsonResponse(
                    {
                        'success': False,
                        'error': 'Invalid JSON payload received.',
                    },
                    status=400,
                )
            text = payload.get('text', '')
            wpm = payload.get('wpm')
        else:
            text = request.POST.get('text', '')
            wpm = request.POST.get('wpm')

        if wpm is None or str(wpm).strip() == "":
            return JsonResponse(
                {
                    'success': False,
                    'error': 'Speaking speed (WPM) is required.',
                },
                status=400,
            )

        try:
            result = calculate_narration(text=text, wpm=wpm)
        except ValueError as exc:
            return JsonResponse(
                {
                    'success': False,
                    'error': str(exc),
                },
                status=400,
            )
        except Exception:
            logger.exception('Unexpected narration calculation failure.')
            return JsonResponse(
                {
                    'success': False,
                    'error': 'An unexpected error occurred during calculation.',
                },
                status=500,
            )

        response_data = {
            'success': True,
            'data': {
                'word_count': result['word_count'],
                'wpm': result['wpm'],
                'duration_seconds': float(result['duration_seconds']),
                'duration_seconds_formatted': str(result['duration_seconds']),
                'duration_minutes': float(result['duration_minutes']),
                'duration_minutes_formatted': str(result['duration_minutes']),
                'duration_display': result['duration_display'],
                'duration_readable': result['duration_readable'],
                'normalized_text': result['normalized_text'],
            },
        }
        return JsonResponse(response_data, status=200)


@method_decorator(ensure_csrf_cookie, name='dispatch')
class TalkingFlyerClipPlannerTestView(View):
    """
    Renders the interactive test interface for the Universal Clip Planning Engine
    and Narration Segmentation System.
    """
    def get(self, request, *args, **kwargs):
        context = {
            'speed_presets': SPEED_PRESET_META,
            'default_wpm': SPEED_PRESETS['conversational'],
            'min_wpm': 60,
            'max_wpm': 240,
            'standard_durations': DEFAULT_STANDARD_DURATIONS,
            'min_clip_duration': MIN_CLIP_DURATION,
            'max_clip_duration': MAX_CLIP_DURATION,
        }
        return render(request, 'calculators/clip_planner_test.html', context)


class ClipPlannerCalculateApiView(View):
    """
    JSON API endpoint for the Universal Clip Planning Engine.
    Accepts POST requests with narration, wpm, clip_options, and segmentation settings.
    """
    def post(self, request, *args, **kwargs):
        content_type = request.content_type or ""
        payload = {}

        if "application/json" in content_type:
            try:
                payload = json.loads(request.body.decode('utf-8'))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return JsonResponse(
                    {
                        'success': False,
                        'error': 'Invalid JSON payload received.',
                    },
                    status=400,
                )
        else:
            # Support form-encoded data
            text = request.POST.get('narration', request.POST.get('text', ''))
            wpm = request.POST.get('wpm')
            clip_options_raw = request.POST.get('clip_options')
            clip_options = None
            if clip_options_raw:
                try:
                    clip_options = json.loads(clip_options_raw)
                except Exception:
                    clip_options = None

            payload = {
                'narration': text,
                'wpm': wpm,
                'clip_options': clip_options,
            }

        # Validate presence of wpm
        if payload.get('wpm') is None or str(payload.get('wpm')).strip() == "":
            return JsonResponse(
                {
                    'success': False,
                    'error': 'Speaking speed (WPM) is required.',
                },
                status=400,
            )

        try:
            engine = UniversalClipPlanningEngine()
            result = engine.calculate(payload)
            return JsonResponse(result, status=200)
        except ValueError as exc:
            return JsonResponse(
                {
                    'success': False,
                    'error': str(exc),
                },
                status=400,
            )
        except Exception:
            logger.exception('Unexpected clip planning failure.')
            return JsonResponse(
                {
                    'success': False,
                    'error': 'An unexpected error occurred during clip planning.',
                },
                status=500,
            )
