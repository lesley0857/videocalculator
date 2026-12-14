import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.pricing.models import CostEstimate, ModelPricing, ProductionTool, ProductionToolPricing
from apps.calculators.models import (FlyerAudioRequirement, FlyerCharacter, FlyerScene, FlyerVisualAsset,
    FlyerVoice,
    TalkingFlyerProductionRequirements)
from apps.video_registry.models import (AccessRoute, Capability, Evidence, Provider, ProviderOffering,
    Specialty, VideoModel, Workflow)
from apps.workspace.models import Project
from apps.pricing.item_costing import resolve_talking_flyer_item_costs
from apps.pricing.services import estimate_production_cost


class TalkingFlyerCustomerFlowTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.provider = Provider.objects.create(name='Customer Flow Studio', slug='customer-flow-studio')
        self.specialty = Specialty.objects.get(slug='video-generation-animation')
        self.provider.specialties.add(self.specialty)
        self.offering = ProviderOffering.objects.create(provider=self.provider, name='Studio API', slug='studio-api', offering_type='api')
        self.offering.specialties.add(self.specialty)
        self.workflow = Workflow.objects.get(slug='text-to-video')
        self.model = VideoModel.objects.create(provider=self.provider, name='Studio Video', slug='studio-video', version='v1')
        self.model.workflows.add(self.workflow)
        self.model.offerings.add(self.offering)
        self.route = AccessRoute.objects.create(offering=self.offering, name='Direct API', route_type='api', pricing_method='per_second')
        self.route.video_models.add(self.model)
        self.price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow, access_route=self.route,
            method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.50'), unit=ModelPricing.Unit.GENERATION,
            currency='USD', effective_from=now - timedelta(days=1),
            verification_status=ModelPricing.Verification.TESTED, evidence_description='Synthetic fixture', checked_at=now)
        self.user = get_user_model().objects.create_user(email='talking-flyer-owner@example.test', password='safe-password')

    def customer_payload(self):
        return {'calculator_type': 'talking_flyer', 'output_currency': 'USD',
            'talking_flyer': {'schema_version': 1, 'script': 'Hello there, buy now.', 'word_count': 4,
                'narration_wpm': 120, 'narration_duration_seconds': '2.00',
                'clip_plan': {'schema_version': 1, 'clip_count': 1,
                    'clips': [{'sequence': 1, 'word_count': 4, 'text': 'Hello there, buy now.',
                        'duration_seconds': '5.00', 'reserved_duration_seconds': '0.00', 'usable_duration_seconds': '5.00'}],
                    'total_planned_generated_duration_seconds': '5.00', 'total_reserved_duration_seconds': '0.00',
                    'total_usable_duration_seconds': '5.00'}},
            'components': [{'video_model_id': str(self.model.pk), 'workflow_slug': self.workflow.slug,
                'specialty_slug': self.specialty.slug, 'provider_id': str(self.provider.pk),
                'offering_id': str(self.offering.pk), 'access_route_id': str(self.route.pk),
                'pricing_record_id': str(self.price.pk), 'clip_sequences': [1],
                'duration_seconds': '5', 'generation_requests': 1, 'clip_count': 1}],
            'operations': [], 'tools': [], 'overheads': [],
            'production': {'desired_final_duration_seconds': '5.00', 'expected_usable_duration_seconds': '5.00'}}

    def test_selected_fixed_generation_price_accepts_clips_shorter_than_configured_output(self):
        now = timezone.now()
        configuration = {
            'audio_mode': 'native_audio',
            'resolution': '720p',
            'aspect_ratio': '16:9',
            'generation_duration_seconds': '8',
        }
        capabilities = [
            ('native_audio', Capability.InputType.FLAG, [], 'supported'),
            ('resolution', Capability.InputType.SELECT, ['720p', '1080p'], ''),
            ('aspect_ratio', Capability.InputType.SELECT, ['16:9', '9:16'], ''),
            ('generation_duration_seconds', Capability.InputType.SELECT, ['4', '6', '8'], ''),
        ]
        for key, input_type, allowed_values, value in capabilities:
            capability = Capability.objects.create(model=self.model, workflow=self.workflow, key=key,
                label=key.replace('_', ' ').title(), status=Capability.Status.SUPPORTED,
                input_type=input_type, allowed_values=allowed_values, value=value)
            Evidence.objects.create(model=self.model, capability=capability,
                classification=Evidence.Classification.OFFICIAL, status=Evidence.Status.CURRENT,
                source_url='https://example.test/model-pricing', verified_at=now)
        price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow,
            access_route=self.route, method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.40'),
            unit=ModelPricing.Unit.GENERATION, currency='USD', configuration=configuration,
            effective_from=now-timedelta(days=1), verification_status=ModelPricing.Verification.TESTED,
            evidence_description='Synthetic duration-scoped price.', checked_at=now)

        payload = self.customer_payload()
        payload['talking_flyer']['clip_plan']['clips'][0]['duration_seconds'] = '7.50'
        payload['talking_flyer']['clip_plan']['clips'][0]['usable_duration_seconds'] = '7.50'
        payload['talking_flyer']['clip_plan']['total_planned_generated_duration_seconds'] = '7.50'
        payload['talking_flyer']['clip_plan']['total_usable_duration_seconds'] = '7.50'
        payload['production']['desired_final_duration_seconds'] = '7.50'
        payload['production']['expected_usable_duration_seconds'] = '7.50'
        payload['components'][0].update({
            'configuration': configuration,
            'pricing_record_id': str(price.pk),
            'duration_seconds': '7.50',
        })

        result, _ = estimate_production_cost(payload, save_snapshot=False)
        self.assertEqual(result['model_costs'][0]['known_cost'], '0.40000000')

        payload['talking_flyer']['clip_plan']['clips'][0]['duration_seconds'] = '8.50'
        payload['talking_flyer']['clip_plan']['clips'][0]['usable_duration_seconds'] = '8.50'
        payload['talking_flyer']['clip_plan']['total_planned_generated_duration_seconds'] = '8.50'
        payload['talking_flyer']['clip_plan']['total_usable_duration_seconds'] = '8.50'
        payload['production']['desired_final_duration_seconds'] = '8.50'
        payload['production']['expected_usable_duration_seconds'] = '8.50'
        payload['components'][0]['duration_seconds'] = '8.50'
        with self.assertRaisesRegex(ValueError, 'clip duration cannot exceed its configured generation duration'):
            estimate_production_cost(payload, save_snapshot=False)

    def test_production_requirements_draft_persists_in_session(self):
        url = reverse('calculators:talking-flyer-requirements-api')
        body = {'characters': [{'name': 'Maya', 'speaks': True, 'voice_requirement': 'Maya voice', 'scene_names': 'Opening, Close'}],
                'scenes': [{'name': 'Opening', 'character_names': 'Maya', 'asset_names': 'Product pack'},
                           {'name': 'Close', 'character_names': 'Maya', 'asset_names': 'Product pack, Close-up'}],
                'voices': [{'name': 'Maya voice', 'kind': 'character-dialogue', 'method': 'existing-recording'}],
                'assets': [{'name': 'Product pack', 'category': 'product', 'shared': True, 'scene_names': 'Opening, Close'},
                           {'name': 'Close-up', 'category': 'scene-image', 'shared': False,
                            'variation_of': 'Product pack', 'scene_names': 'Close'}],
                'audio': [], 'confirmed': True}
        response = self.client.post(url, data=json.dumps(body), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        loaded = self.client.get(url)
        self.assertEqual(loaded.json()['breakdown']['characters'][0]['name'], 'Maya')
        self.assertTrue(loaded.json()['breakdown']['characters'][0]['id'])
        self.assertTrue(loaded.json()['breakdown']['confirmed'])
        self.assertEqual(FlyerCharacter.objects.get(name='Maya').scenes.count(), 2)
        self.assertEqual(FlyerCharacter.objects.get(name='Maya').voice.name, 'Maya voice')
        self.assertEqual(FlyerScene.objects.get(name='Opening').assets.count(), 1)
        self.assertEqual(FlyerScene.objects.get(name='Close').assets.count(), 2)
        self.assertEqual(FlyerVisualAsset.objects.get(name='Product pack').scenes.count(), 2)
        self.assertEqual(FlyerVisualAsset.objects.get(name='Close-up').variation_of.name, 'Product pack')
        revised = json.loads(json.dumps(body))
        revised['assets'] = [asset for asset in revised['assets'] if asset['name'] != 'Close-up']
        revised['scenes'][1]['asset_names'] = 'Product pack'
        self.client.post(url, data=json.dumps(revised), content_type='application/json')
        self.assertTrue(FlyerVisualAsset.objects.filter(name='Product pack').exists())
        self.assertFalse(FlyerVisualAsset.objects.filter(name='Close-up').exists())
        self.assertEqual(FlyerScene.objects.get(name='Close').assets.count(), 1)
        revised['characters'][0]['speaks'] = False
        revised['characters'][0]['voice_requirement'] = ''
        self.client.post(url, data=json.dumps(revised), content_type='application/json')
        maya = FlyerCharacter.objects.get(name='Maya')
        self.assertFalse(maya.speaks)
        self.assertIsNone(maya.voice_id)
        revised['characters'] = []
        revised['scenes'][0]['character_names'] = ''
        revised['scenes'][1]['character_names'] = ''
        self.client.post(url, data=json.dumps(revised), content_type='application/json')
        self.assertFalse(FlyerCharacter.objects.filter(name='Maya').exists())
        self.assertTrue(FlyerVisualAsset.objects.filter(name='Product pack').exists())

    def test_production_requirements_reject_cross_session_record_ids(self):
        url = reverse('calculators:talking-flyer-requirements-api')
        character_id = '14bf91b8-6bfb-4dcb-b7ce-99031c84c763'
        payload = {'characters': [{'id': character_id, 'name': 'Private character'}]}
        self.assertEqual(self.client.post(url, data=json.dumps(payload), content_type='application/json').status_code, 200)
        other_client = Client()
        response = other_client.post(url, data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_production_requirements_reject_invalid_collection(self):
        url = reverse('calculators:talking-flyer-requirements-api')
        response = self.client.post(url, data=json.dumps({'scenes': 'not-a-list'}), content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_customer_entry_points_and_specialty_flow_render(self):
        for url in (reverse('calculators:talking-flyer'), reverse('products:list'), reverse('calculators:index'), reverse('home')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        page = self.client.get(reverse('calculators:talking-flyer'))
        self.assertContains(page, 'Calculate narration timing')
        self.assertContains(page, 'Scriptwriting and Creative Development')
        html = page.content.decode()
        self.assertContains(page, 'id="tf-script"')
        self.assertContains(page, 'required placeholder="Paste your promotional narration here')
        for obsolete in ('tf-script-source', 'tf-project-title', 'tf-script-working-title',
                         'tf-project-idea', 'tf-original-prompt', 'tf-additional-context'):
            self.assertNotIn(f'id="{obsolete}"', html)
        self.assertNotIn('How was this script prepared?', html)
        self.assertNotIn('id="tf-production-requirements"', html)
        self.assertNotIn('Production requirements</h2>', html)
        self.assertContains(page, 'Characters and people')
        self.assertContains(page, 'Visual asset inventory')
        self.assertContains(page, 'Voices and dialogue')
        self.assertContains(page, 'Plan clips and script segments')
        self.assertContains(page, 'tf-clip-assignments')
        self.assertContains(page, 'video-generation-animation')
        for step in range(7):
            self.assertContains(page, f'data-progress="{step}"')
            self.assertContains(page, f'data-step="{step}"')
        self.assertContains(page, 'Preferred maximum clip duration')
        self.assertContains(page, 'They reduce narration capacity')

    def test_existing_narration_and_clip_apis_drive_the_customer_plan(self):
        narration = self.client.post(reverse('calculators:narration-calculate-api'),
            data=json.dumps({'text': 'Hello there, buy now.', 'wpm': 120}), content_type='application/json')
        self.assertEqual(narration.status_code, 200)
        self.assertEqual(narration.json()['data']['word_count'], 4)
        self.assertEqual(narration.json()['data']['wpm'], 120)
        invalid_speed = self.client.post(reverse('calculators:narration-calculate-api'),
            data=json.dumps({'text': 'Words here', 'wpm': 59}), content_type='application/json')
        self.assertEqual(invalid_speed.status_code, 400)
        plan = self.client.post(reverse('calculators:clip-planner-calculate-api'), data=json.dumps({
            'narration': 'Hello there, buy now.', 'wpm': 120,
            'clip_options': [{'duration_seconds': 5, 'reserved_seconds': 0}],
            'segmentation': {'sentence_boundary_preference': True, 'sentence_boundary_tolerance': .2},
        }), content_type='application/json')
        self.assertEqual(plan.status_code, 200, plan.content.decode())
        self.assertTrue(plan.json()['validation']['is_valid'])
        self.assertEqual(plan.json()['clips'][0]['narration_text'], 'Hello there, buy now.')

    def test_generation_priced_models_can_use_a_request_count_distinct_from_clip_count(self):
        payload=self.customer_payload()
        payload['components'][0]['generation_requests']=3
        estimate=self.client.post(reverse('pricing:estimate'),data=json.dumps(payload),content_type='application/json')
        self.assertEqual(estimate.status_code,200,estimate.content.decode())
        self.assertEqual(estimate.json()['model_costs'][0]['base_units'],'3')
        self.assertEqual(estimate.json()['model_costs'][0]['attempts_expected_or_actual'],3)

    def test_unexpected_narration_exception_is_logged_but_response_stays_generic(self):
        with patch(
            'apps.calculators.views.calculate_narration',
            side_effect=RuntimeError('synthetic private failure'),
        ):
            with self.assertLogs('apps.calculators.views', level='ERROR') as captured:
                response = self.client.post(
                    reverse('calculators:narration-calculate-api'),
                    {'text': 'Hello', 'wpm': 120},
                )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()['error'],
            'An unexpected error occurred during calculation.',
        )
        self.assertIn('Traceback (most recent call last):', captured.output[0])
        self.assertIn('synthetic private failure', captured.output[0])

    def test_unexpected_clip_planning_exception_is_logged_but_response_stays_generic(self):
        with patch(
            'apps.calculators.views.UniversalClipPlanningEngine.calculate',
            side_effect=RuntimeError('synthetic private failure'),
        ):
            with self.assertLogs('apps.calculators.views', level='ERROR') as captured:
                response = self.client.post(
                    reverse('calculators:clip-planner-calculate-api'),
                    data=json.dumps({'narration': 'Hello', 'wpm': 120}),
                    content_type='application/json',
                )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()['error'],
            'An unexpected error occurred during clip planning.',
        )
        self.assertIn('Traceback (most recent call last):', captured.output[0])
        self.assertIn('synthetic private failure', captured.output[0])

    def test_specialty_selection_estimate_and_anonymous_save_return_flow(self):
        response = self.client.get(reverse('video_registry:specialty-providers', args=[self.specialty.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['results'][0]['slug'], self.provider.slug)
        model_list = self.client.get(reverse('video_registry:model-list'), {'specialty': self.specialty.slug,
            'provider': self.provider.slug, 'offering': str(self.offering.pk), 'access_route': str(self.route.pk)})
        self.assertEqual(model_list.status_code, 200)
        self.assertEqual(model_list.json()['results'][0]['version'], 'v1')

        payload = self.customer_payload()
        estimate_response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(estimate_response.status_code, 200, estimate_response.content.decode())
        self.assertNotIn('estimate_id', estimate_response.json())
        self.assertEqual(CostEstimate.objects.count(), 0)

        prepare = self.client.post(reverse('calculators:talking-flyer-save-prepare'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(prepare.status_code, 200, prepare.content.decode())
        self.assertEqual(prepare.json()['next_url'], '/accounts/login/?next=/calculators/talking-flyer/save/')
        self.assertTrue(self.client.login(email=self.user.email, password='safe-password'))
        save_page = self.client.get(reverse('calculators:talking-flyer-save'))
        self.assertContains(save_page, 'Choose a project')
        saved = self.client.post(reverse('calculators:talking-flyer-save'), {'project_name':'Flyer launch project'})
        self.assertEqual(saved.status_code, 302)
        estimate = CostEstimate.objects.get()
        self.assertEqual(estimate.calculator_type, CostEstimate.CalculatorType.TALKING_FLYER)
        self.assertEqual(estimate.project.name, 'Flyer launch project')
        self.assertEqual(estimate.inputs['talking_flyer']['clip_plan']['clips'][0]['duration_seconds'], '5.00')
        self.assertEqual(estimate.result['commercial']['total_estimated_production_cost'], '0.50')
        self.assertIn('resolved_snapshot', estimate.inputs)
        self.assertEqual(self.client.get(saved.url).status_code, 200)
        self.assertContains(self.client.get(saved.url), 'Talking Flyer')

    def test_save_rejects_foreign_projects_and_missing_customer_inputs(self):
        payload = self.customer_payload()
        invalid = payload | {'calculator_type':'video_generation'}
        self.assertEqual(self.client.post(reverse('calculators:talking-flyer-save-prepare'),
            data=json.dumps(invalid), content_type='application/json').status_code, 400)
        self.client.force_login(self.user)
        prepare = self.client.post(reverse('calculators:talking-flyer-save-prepare'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(prepare.status_code, 200)
        foreign = get_user_model().objects.create_user(email='other-owner@example.test', password='safe-password')
        foreign_project = Project.objects.create(owner=foreign, name='Not yours')
        response = self.client.post(reverse('calculators:talking-flyer-save'), {'project_id':str(foreign_project.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Choose one of your active projects.')
        self.assertEqual(CostEstimate.objects.count(), 0)

    def test_anonymous_save_context_survives_registration_return(self):
        payload = self.customer_payload()
        prepare = self.client.post(reverse('calculators:talking-flyer-save-prepare'),
            data=json.dumps(payload), content_type='application/json')
        self.assertEqual(prepare.status_code, 200)
        register_url = '/accounts/register/?next=%2Fcalculators%2Ftalking-flyer%2Fsave%2F'
        registration = self.client.post(register_url, {'email':'new-flyer-owner@example.test',
            'first_name':'Flyer', 'last_name':'Owner', 'password1':'Strong-TalkingFlyer-2026!',
            'password2':'Strong-TalkingFlyer-2026!'})
        self.assertEqual(registration.status_code, 302)
        self.assertEqual(registration.url, '/calculators/talking-flyer/save/')
        self.assertContains(self.client.get(registration.url), 'Choose a project')

    def test_asset_catalogue_selection_is_validated_and_persisted_per_item(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Image Suite', slug='image-suite', offering_type='software')
        offering.specialties.add(image)
        tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Asset editor',
            slug='asset-editor', kind=ProductionTool.Kind.SUBSCRIPTION, activities=['visual_assets'],
            production_stages=['image_visual_assets'])
        asset_id = '30000000-0000-4000-8000-000000000001'
        url = reverse('calculators:talking-flyer-requirements-api')
        body = {'characters': [], 'scenes': [], 'voices': [],
            'assets': [{'id': asset_id, 'name': 'Shared product image', 'shared': True}], 'audio': [],
            'catalogue_selections': {f'assets:{asset_id}': {'entity_type': 'tool', 'entity_id': str(tool.pk),
            'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk),
            'assumptions': {'quantity': '2', 'billable_quantity': '2',
                'quantity_source': 'user_estimate', 'sourcing_method': 'stock'}}}}
        response = self.client.post(url, data=json.dumps(body), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(response.json()['catalogue_selections'][f'assets:{asset_id}']['entity_id'], str(tool.pk))
        self.assertEqual(response.json()['catalogue_selections'][f'assets:{asset_id}']['assumptions']['sourcing_method'], 'stock')
        loaded = self.client.get(url).json()
        self.assertEqual(loaded['catalogue_selections'][f'assets:{asset_id}']['label'], 'Customer Flow Studio · Asset editor')
        invalid = json.loads(json.dumps(body))
        invalid['catalogue_selections'][f'assets:{asset_id}']['provider_id'] = str(self.user.pk)
        self.assertEqual(self.client.post(url, data=json.dumps(invalid), content_type='application/json').status_code, 400)

    def test_selected_stock_and_subscription_asset_providers_are_returned_in_results(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        requirements = TalkingFlyerProductionRequirements.objects.create()
        selections = {}
        for name, slug, activities, cost_type, method in (
            ('Pexels', 'test-pexels', ['stock_assets', 'visual_assets'],
             ProductionToolPricing.CostType.USAGE, ProductionToolPricing.Method.PER_UNIT),
            ('Canva', 'test-canva', ['visual_assets', 'image_generation'],
             ProductionToolPricing.CostType.SUBSCRIPTION, ProductionToolPricing.Method.MONTHLY_SUBSCRIPTION),
        ):
            provider = Provider.objects.create(name=name, slug=slug)
            provider.specialties.add(image)
            offering = ProviderOffering.objects.create(provider=provider, name=f'{name} visuals',
                slug=f'{slug}-offering', offering_type='software')
            offering.specialties.add(image)
            tool = ProductionTool.objects.create(provider=provider, offering=offering,
                name=f'{name} Visuals', slug=f'{slug}-tool', kind=ProductionTool.Kind.SUBSCRIPTION,
                activities=activities, production_stages=['image_visual_assets'])
            price = ProductionToolPricing.objects.create(tool=tool, name='Free access',
                cost_type=cost_type, method=method, rate=Decimal('0'), currency='USD',
                unit='month' if name == 'Canva' else 'licensed asset',
                allocation_method=ProductionToolPricing.Allocation.MANUAL if name == 'Canva' else '',
                effective_from=timezone.now()-timedelta(days=1))
            asset = FlyerVisualAsset.objects.create(requirements=requirements, name=f'{name} asset')
            selections[f'assets:{asset.pk}'] = {
                'entity_type': 'tool', 'entity_id': str(tool.pk), 'provider_id': str(provider.pk),
                'offering_id': str(offering.pk), 'pricing_record_id': str(price.pk),
                'assumptions': {'quantity': '1', 'billable_quantity': '1',
                    'billing_unit': 'month' if name == 'Canva' else 'licensed asset',
                    'quantity_source': 'user_estimate',
                    'sourcing_method': 'ai_generated' if name == 'Canva' else 'stock'}
            }
        requirements.catalogue_selections = selections
        requirements.save(update_fields=('catalogue_selections',))

        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)

        lines = {line['item_name'].split()[0]: line for line in result['production_item_costs']}
        self.assertEqual(lines['Pexels']['resolved_catalogue']['provider_name'], 'Pexels')
        self.assertEqual(lines['Canva']['resolved_catalogue']['provider_name'], 'Canva')

    def test_item_cost_resolver_preserves_shared_asset_and_variation_identity(self):
        specialty = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(specialty)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Asset tools', slug='asset-tools', offering_type='software')
        offering.specialties.add(specialty)
        tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Asset editor',
            slug='resolver-asset-editor', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['visual_assets'], production_stages=['image_visual_assets'])
        now = timezone.now()
        zero_price = ProductionToolPricing.objects.create(tool=tool, name='Verified free use',
            cost_type=ProductionToolPricing.CostType.USAGE, method=ProductionToolPricing.Method.PER_UNIT,
            rate=Decimal('0'), currency='USD', unit='image', effective_from=now - timedelta(days=1),
            verification_status=ProductionToolPricing.Verification.TESTED,
            evidence_description='Fixture verification', checked_at=now)
        requirements = TalkingFlyerProductionRequirements.objects.create()
        scene_a = FlyerScene.objects.create(requirements=requirements, name='Scene A')
        scene_b = FlyerScene.objects.create(requirements=requirements, name='Scene B')
        shared = FlyerVisualAsset.objects.create(requirements=requirements, name='Shared', shared=True)
        shared.scenes.add(scene_a, scene_b)
        variation = FlyerVisualAsset.objects.create(requirements=requirements, name='Variation', shared=False, variation_of=shared)
        variation.scenes.add(scene_b)
        requirements.catalogue_selections = {
            f'assets:{shared.pk}': {'entity_type': 'tool', 'entity_id': str(tool.pk),
                'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk)},
            f'assets:{variation.pk}': {'entity_type': 'tool', 'entity_id': str(tool.pk),
                'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk)},
        }
        requirements.save(update_fields=('catalogue_selections',))
        rows = resolve_talking_flyer_item_costs(requirements, at=now)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row['item_id'] for row in rows}, {str(shared.pk), str(variation.pk)})
        shared_row = next(row for row in rows if row['item_id'] == str(shared.pk))
        variation_row = next(row for row in rows if row['item_id'] == str(variation.pk))
        self.assertEqual(shared_row['relationships']['scene_ids'], sorted([str(scene_a.pk), str(scene_b.pk)]))
        self.assertEqual(variation_row['relationships']['variation_of'], str(shared.pk))
        self.assertEqual(shared_row['pricing']['id'], str(zero_price.pk))
        self.assertEqual(Decimal(shared_row['pricing']['rate']), Decimal('0'))
        self.assertEqual(shared_row['resolution_status'], 'incomplete')  # quantity is deliberately not inferred
        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)
        free_lines = [line for line in result['production_item_costs'] if line['pricing'] and line['pricing']['id'] == str(zero_price.pk)]
        self.assertEqual(len(free_lines), 2)  # one shared asset identity and one separate variation
        self.assertTrue(all(line['cost_status'] == 'priced_zero' and line['estimated_cost'] == '0.00' for line in free_lines))

    def test_item_cost_resolver_rejects_foreign_owner_and_billing_unit_mismatch(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Mismatch tools', slug='mismatch-tools', offering_type='software')
        offering.specialties.add(image)
        tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Metered image tool',
            slug='metered-image-tool', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['visual_assets'], production_stages=['image_visual_assets'])
        now = timezone.now()
        ProductionToolPricing.objects.create(tool=tool, name='Per image', cost_type='usage', method='per_unit',
            rate=Decimal('0.10'), currency='USD', unit='image', effective_from=now - timedelta(days=1))
        other = get_user_model().objects.create_user(email='foreign-cost-owner@example.test', password='safe-password')
        foreign_requirements = TalkingFlyerProductionRequirements.objects.create(owner=other)
        foreign_asset = FlyerVisualAsset.objects.create(requirements=foreign_requirements, name='Private')
        with self.assertRaisesRegex(ValueError, 'another user'):
            resolve_talking_flyer_item_costs(foreign_requirements, at=now, owner=self.user)
        requirements = TalkingFlyerProductionRequirements.objects.create()
        asset = FlyerVisualAsset.objects.create(requirements=requirements, name='Unit check')
        requirements.catalogue_selections = {f'assets:{asset.pk}': {'entity_type': 'tool',
            'entity_id': str(tool.pk), 'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk),
            'assumptions': {'quantity': '2', 'billing_unit': 'minute', 'quantity_source': 'user_estimate'}}}
        requirements.save(update_fields=('catalogue_selections',))
        with self.assertRaisesRegex(ValueError, 'billing unit'):
            resolve_talking_flyer_item_costs(requirements, at=now)
        requirements.catalogue_selections[f'assets:{asset.pk}']['assumptions'] = {
            'quantity': '2', 'billing_unit': 'image', 'quantity_source': 'provider_reported_actual'}
        requirements.save(update_fields=('catalogue_selections',))
        with self.assertRaisesRegex(ValueError, 'server controlled'):
            resolve_talking_flyer_item_costs(requirements, at=now)
        requirements.catalogue_selections[f'assets:{asset.pk}']['assumptions'] = {
            'quantity': '2', 'billing_unit': 'image', 'quantity_source': 'user_estimate',
            'allowance': {'included_quantity': '100', 'remaining_quantity': '20',
                'unit': 'minute', 'source': 'user_estimate'}}
        requirements.save(update_fields=('catalogue_selections',))
        with self.assertRaisesRegex(ValueError, 'allowance unit'):
            resolve_talking_flyer_item_costs(requirements, at=now)

    def test_item_cost_resolver_resolves_voice_audio_and_model_prices_per_item(self):
        now = timezone.now()
        voice_specialty = Specialty.objects.get(slug='voice-narration')
        music_specialty = Specialty.objects.get(slug='music-sound-effects')
        image_specialty = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(voice_specialty, music_specialty, image_specialty)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Voice services', slug='voice-services', offering_type='software')
        offering.specialties.add(voice_specialty, music_specialty, image_specialty)
        voice_tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Voice tool',
            slug='resolver-voice-tool', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['voice_narration'], production_stages=['voice_audio_production'])
        audio_tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Music tool',
            slug='resolver-music-tool', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['music'], production_stages=['voice_audio_production'])
        voice_price = ProductionToolPricing.objects.create(tool=voice_tool, name='Voice minute',
            cost_type='usage', method='per_unit', rate=Decimal('0.20'), currency='USD', unit='minute',
            effective_from=now - timedelta(days=1))
        audio_price = ProductionToolPricing.objects.create(tool=audio_tool, name='Music minute',
            cost_type='usage', method='per_unit', rate=Decimal('0.10'), currency='USD', unit='minute',
            effective_from=now - timedelta(days=1))
        image_provider = Provider.objects.create(name='Remote Image Lab', slug='remote-image-lab')
        image_provider.specialties.add(image_specialty)
        image_offering = ProviderOffering.objects.create(provider=image_provider, name='Image API',
            slug='remote-image-api', offering_type='api')
        image_offering.specialties.add(image_specialty)
        model = VideoModel.objects.create(provider=image_provider, name='Image model', slug='resolver-image-model',
            version='v1', production_stages=['image_visual_assets'])
        model.offerings.add(image_offering)
        model_price = ModelPricing.objects.create(video_model=model, method=ModelPricing.Method.FIXED_GENERATION,
            rate=Decimal('0.05'), unit=ModelPricing.Unit.GENERATION, currency='USD', effective_from=now - timedelta(days=1))
        requirements = TalkingFlyerProductionRequirements.objects.create()
        voice = FlyerVoice.objects.create(requirements=requirements, name='Narration', method='new-text-to-speech')
        audio = FlyerAudioRequirement.objects.create(requirements=requirements, name='Music', kind='background-music')
        asset = FlyerVisualAsset.objects.create(requirements=requirements, name='Artwork')
        requirements.catalogue_selections = {
            f'voices:{voice.pk}': {'entity_type': 'tool', 'entity_id': str(voice_tool.pk),
                'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk)},
            f'audio:{audio.pk}': {'entity_type': 'tool', 'entity_id': str(audio_tool.pk),
                'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk)},
            f'assets:{asset.pk}': {'entity_type': 'model', 'entity_id': str(model.pk),
                'provider_id': str(image_provider.pk), 'offering_id': str(image_offering.pk)},
        }
        requirements.save(update_fields=('catalogue_selections',))
        rows = resolve_talking_flyer_item_costs(requirements, at=now)
        self.assertEqual({row['item_type'] for row in rows}, {'asset', 'voice', 'audio'})
        by_id = {row['item_id']: row for row in rows}
        self.assertEqual(by_id[str(voice.pk)]['pricing']['id'], str(voice_price.pk))
        self.assertEqual(by_id[str(audio.pk)]['pricing']['id'], str(audio_price.pk))
        self.assertEqual(by_id[str(asset.pk)]['pricing']['id'], str(model_price.pk))

    def test_item_cost_resolver_rejects_contradictory_attempts(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Attempt tools', slug='attempt-tools', offering_type='software')
        offering.specialties.add(image)
        tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Attempt editor',
            slug='attempt-editor', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['visual_assets'], production_stages=['image_visual_assets'])
        requirements = TalkingFlyerProductionRequirements.objects.create()
        asset = FlyerVisualAsset.objects.create(requirements=requirements, name='Attempts')
        requirements.catalogue_selections = {f'assets:{asset.pk}': {'entity_type': 'tool',
            'entity_id': str(tool.pk), 'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk),
            'assumptions': {'actual_attempts': 3, 'successful_attempts': 2, 'failed_attempts': 2}}}
        requirements.save(update_fields=('catalogue_selections',))
        with self.assertRaisesRegex(ValueError, 'must equal actual_attempts'):
            resolve_talking_flyer_item_costs(requirements, at=timezone.now())

    def test_asset_per_unit_selection_calculates_item_and_stage_cost(self):
        specialty = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(specialty)
        offering = ProviderOffering.objects.create(
            provider=self.provider, name='Asset meter', slug='asset-meter',
            offering_type='api',
        )
        offering.specialties.add(specialty)
        tool = ProductionTool.objects.create(
            provider=self.provider, offering=offering, name='Metered asset service',
            slug='metered-asset-service', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['visual_assets'], production_stages=['image_visual_assets'],
        )
        now = timezone.now()
        price = ProductionToolPricing.objects.create(
            tool=tool, name='Verified per image', cost_type='usage',
            method='per_unit', rate=Decimal('0.25'), currency='USD', unit='image',
            effective_from=now - timedelta(days=1),
            verification_status=ProductionToolPricing.Verification.TESTED,
            evidence_description='Test asset price',
            checked_at=now,
        )
        requirements = TalkingFlyerProductionRequirements.objects.create()
        asset = FlyerVisualAsset.objects.create(
            requirements=requirements, name='Campaign hero', shared=False,
        )
        requirements.catalogue_selections = {
            f'assets:{asset.pk}': {
                'entity_type': 'tool', 'entity_id': str(tool.pk),
                'provider_id': str(self.provider.pk), 'offering_id': str(offering.pk),
                'pricing_record_id': str(price.pk),
                'assumptions': {
                    'quantity': '3', 'billable_quantity': '3',
                    'billing_unit': 'image', 'quantity_source': 'user_estimate',
                    'sourcing_method': 'ai_generated',
                },
            },
        }
        requirements.save(update_fields=('catalogue_selections',))
        result, _ = estimate_production_cost(
            self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements,
        )
        line = next(row for row in result['production_item_costs'] if row['item_id'] == str(asset.pk))
        self.assertEqual(line['cost_status'], 'priced')
        self.assertEqual(line['estimated_cost'], '0.75')
        visual_stage = next(
            row for row in result['production_stages']
            if row['stage_id'] == 'image_visual_assets'
        )
        self.assertEqual(visual_stage['total_stage_cost'], '0.75')

    def test_selected_image_model_price_persists_configuration_and_variation_total(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        provider = Provider.objects.create(name='Configured Image Provider', slug='configured-image-provider')
        provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=provider, name='Image API',
            slug='configured-image-api', offering_type='api')
        offering.specialties.add(image)
        workflow, _ = Workflow.objects.get_or_create(name='Image generation', slug='image-generation')
        model = VideoModel.objects.create(provider=provider, name='Configured Image Model',
            slug='configured-image-model', version='v1', production_stages=['image_visual_assets'])
        model.offerings.add(offering)
        model.workflows.add(workflow)
        route = AccessRoute.objects.create(offering=offering, name='Direct image API',
            route_type='api', pricing_method='per_use')
        route.video_models.add(model)
        configuration = {'quality': 'high', 'resolution': '1024x1024', 'aspect_ratio': '1:1'}
        price = ModelPricing.objects.create(video_model=model, workflow=workflow, access_route=route,
            method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.10'),
            unit=ModelPricing.Unit.GENERATION, currency='USD', configuration=configuration,
            effective_from=timezone.now()-timedelta(days=1))
        url = reverse('calculators:talking-flyer-requirements-api')
        initial = {'characters': [], 'scenes': [
                {'name': 'Hero scene', 'asset_names': 'Campaign image'},
                {'name': 'Close-up scene', 'asset_names': 'Campaign image'},
            ], 'voices': [],
            'assets': [{'name': 'Campaign image', 'shared': True,
                'scene_names': 'Hero scene, Close-up scene'}], 'audio': [], 'confirmed': True}
        created = self.client.post(url, data=json.dumps(initial), content_type='application/json')
        self.assertEqual(created.status_code, 200, created.content.decode())
        asset = created.json()['breakdown']['assets'][0]
        key = f"assets:{asset['id']}"
        selection = {'entity_type': 'model', 'entity_id': str(model.pk),
            'provider_id': str(provider.pk), 'offering_id': str(offering.pk),
            'access_route_id': str(route.pk), 'pricing_record_id': str(price.pk),
            'configuration': configuration, 'label': 'Configured image model',
            'assumptions': {'quantity': '2', 'billable_quantity': '3',
                'billing_unit': 'generation', 'quantity_source': 'user_estimate',
                'sourcing_method': 'ai_generated', 'total_variations': '1',
                'requested_configuration': configuration}}
        updated = self.client.post(url, data=json.dumps({**initial,
            'assets': [{'id': asset['id'], 'name': 'Campaign image', 'shared': True,
                'scene_names': 'Hero scene, Close-up scene'}],
            'catalogue_selections': {key: selection}}), content_type='application/json')
        self.assertEqual(updated.status_code, 200, updated.content.decode())
        persisted = updated.json()['catalogue_selections'][key]
        self.assertEqual(persisted['configuration'], configuration)
        self.assertEqual(persisted['pricing_record_id'], str(price.pk))

        record = TalkingFlyerProductionRequirements.objects.get(session_key=self.client.session.session_key)
        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=record)
        line = next(row for row in result['production_item_costs'] if row['item_id'] == asset['id'])
        self.assertEqual(line['cost_status'], 'priced')
        self.assertEqual(line['estimated_cost'], '0.30')
        visual_stage = next(row for row in result['production_stages']
            if row['stage_id'] == 'image_visual_assets')
        self.assertEqual(visual_stage['total_stage_cost'], '0.30')
        scene_costs = {row['scene_name']: row['total_cost'] for row in result['production_scene_costs']}
        self.assertEqual(scene_costs, {'Hero scene': '0.30', 'Close-up scene': '0.30'})

    def test_unselected_visual_asset_marks_operation_and_scene_incomplete(self):
        url = reverse('calculators:talking-flyer-requirements-api')
        requirements_data = {
            'characters': [], 'scenes': [{'name': 'Opening', 'asset_names': 'Opening image'}],
            'voices': [], 'assets': [{'name': 'Opening image', 'scene_names': 'Opening'}],
            'audio': [], 'confirmed': True,
        }
        response = self.client.post(url, data=json.dumps(requirements_data),
            content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        requirements = TalkingFlyerProductionRequirements.objects.get(
            session_key=self.client.session.session_key)

        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)

        item = next(row for row in result['production_item_costs'] if row['item_name'] == 'Opening image')
        self.assertEqual(item['cost_status'], 'incomplete')
        stage = next(row for row in result['production_stages']
            if row['stage_id'] == 'image_visual_assets')
        self.assertEqual(stage['status'], 'incomplete')
        self.assertIsNone(stage['total_stage_cost'])
        self.assertEqual(result['production_scene_costs'][0]['status'], 'incomplete')

    def test_asset_formula_rejects_unlabelled_token_quantities(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        provider = Provider.objects.create(name='Formula Image Provider', slug='formula-image-provider')
        provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=provider, name='Formula Image API',
            slug='formula-image-api', offering_type='api')
        offering.specialties.add(image)
        workflow, _ = Workflow.objects.get_or_create(name='Image generation', slug='image-generation')
        model = VideoModel.objects.create(provider=provider, name='Formula Image Model',
            slug='formula-image-model', version='v1', production_stages=['image_visual_assets'])
        model.offerings.add(offering)
        model.workflows.add(workflow)
        route = AccessRoute.objects.create(offering=offering, name='Direct formula API',
            route_type='api', pricing_method='per_use')
        route.video_models.add(model)
        price = ModelPricing.objects.create(video_model=model, workflow=workflow, access_route=route,
            method=ModelPricing.Method.FORMULA, rate=None, unit=ModelPricing.Unit.FORMULA,
            currency='USD', formula_spec={'schema_version': 1, 'components': [
                {'key': 'input_tokens', 'quantity_key': 'image_input_tokens', 'unit': 'token', 'rate': '1'},
                {'key': 'output_tokens', 'quantity_key': 'image_output_tokens', 'unit': 'token', 'rate': '2'},
            ]}, effective_from=timezone.now()-timedelta(days=1))
        requirements = TalkingFlyerProductionRequirements.objects.create()
        asset = FlyerVisualAsset.objects.create(requirements=requirements, name='Formula asset')
        requirements.catalogue_selections = {f'assets:{asset.pk}': {
            'entity_type': 'model', 'entity_id': str(model.pk), 'provider_id': str(provider.pk),
            'offering_id': str(offering.pk), 'access_route_id': str(route.pk),
            'pricing_record_id': str(price.pk), 'configuration': {},
            'assumptions': {'quantity': '2', 'billable_quantity': '2',
                'quantity_source': 'user_estimate', 'formula_quantities': {
                    'image_input_tokens': '0', 'image_output_tokens': '2'}}}}
        requirements.save(update_fields=('catalogue_selections',))
        with self.assertRaisesRegex(ValueError, 'labeled user_estimate'):
            resolve_talking_flyer_item_costs(requirements, at=timezone.now())

    def test_estimated_image_formula_contributes_to_operation_total(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        provider = Provider.objects.create(name='Estimated Image Provider', slug='estimated-image-provider')
        provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=provider, name='Estimated Image API',
            slug='estimated-image-api', offering_type='api')
        offering.specialties.add(image)
        workflow, _ = Workflow.objects.get_or_create(name='Image generation', slug='image-generation')
        model = VideoModel.objects.create(provider=provider, name='Estimated Image Model',
            slug='estimated-image-model', version='v1', production_stages=['image_visual_assets'],
            calculator_types=['talking_flyer'])
        model.offerings.add(offering)
        model.workflows.add(workflow)
        route = AccessRoute.objects.create(offering=offering, name='Estimated Image Route',
            route_type='api', pricing_method='per_use')
        route.video_models.add(model)
        price = ModelPricing.objects.create(video_model=model, workflow=workflow, access_route=route,
            method=ModelPricing.Method.FORMULA, rate=None, unit=ModelPricing.Unit.FORMULA,
            currency='USD', formula_spec={'schema_version': 1, 'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token', 'rate': '0.000005'},
                {'key': 'image_output', 'quantity_key': 'image_output_tokens', 'unit': 'token', 'rate': '0.000032'},
            ]}, effective_from=timezone.now()-timedelta(days=1))
        requirements = TalkingFlyerProductionRequirements.objects.create()
        asset = FlyerVisualAsset.objects.create(requirements=requirements, name='Estimated campaign image')
        requirements.catalogue_selections = {f'assets:{asset.pk}': {
            'entity_type': 'model', 'entity_id': str(model.pk), 'provider_id': str(provider.pk),
            'offering_id': str(offering.pk), 'access_route_id': str(route.pk),
            'pricing_record_id': str(price.pk), 'configuration': {},
            'assumptions': {'quantity': '1', 'billable_quantity': '1',
                'quantity_source': 'user_estimate', 'sourcing_method': 'ai_generated',
                'formula_quantities': {'text_input_tokens': '1000', 'image_output_tokens': '2000'},
                'formula_quantities_source': 'user_estimate'}}}
        requirements.save(update_fields=('catalogue_selections',))

        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)

        line = next(row for row in result['production_item_costs'] if row['item_id'] == str(asset.pk))
        self.assertEqual(line['cost_status'], 'priced')
        self.assertEqual(line['estimated_cost'], '0.07')
        image_stage = next(row for row in result['production_stages']
            if row['stage_id'] == 'image_visual_assets')
        self.assertEqual(image_stage['total_stage_cost'], '0.07')

    def test_voice_per_second_selection_calculates_billable_duration(self):
        voice_specialty = Specialty.objects.get(slug='voice-narration')
        provider = Provider.objects.create(name='Voice Cost Provider', slug='voice-cost-provider')
        provider.specialties.add(voice_specialty)
        offering = ProviderOffering.objects.create(provider=provider, name='Voice API',
            slug='voice-cost-api', offering_type='api')
        offering.specialties.add(voice_specialty)
        workflow, _ = Workflow.objects.get_or_create(name='Text to speech', slug='text-to-speech')
        model = VideoModel.objects.create(provider=provider, name='Voice Cost Model',
            slug='voice-cost-model', version='v1', production_stages=['voice_audio_production'],
            calculator_types=['talking_flyer'])
        model.offerings.add(offering)
        model.workflows.add(workflow)
        route = AccessRoute.objects.create(offering=offering, name='Voice direct API',
            route_type='api', pricing_method='per_use')
        route.video_models.add(model)
        price = ModelPricing.objects.create(video_model=model, workflow=workflow, access_route=route,
            method=ModelPricing.Method.PER_SECOND, rate=Decimal('0.10'), unit=ModelPricing.Unit.SECOND,
            currency='USD', minimum_billable_seconds=Decimal('5'),
            billing_increment_seconds=Decimal('2'), effective_from=timezone.now()-timedelta(days=1))
        requirements = TalkingFlyerProductionRequirements.objects.create()
        voice = FlyerVoice.objects.create(requirements=requirements, name='Narration voice')
        requirements.catalogue_selections = {f'voices:{voice.pk}': {
            'entity_type': 'model', 'entity_id': str(model.pk), 'provider_id': str(provider.pk),
            'offering_id': str(offering.pk), 'access_route_id': str(route.pk),
            'pricing_record_id': str(price.pk),
            'assumptions': {'quantity': '4.5', 'billable_quantity': '4.5',
                'billing_unit': 'second', 'quantity_source': 'user_estimate'}}}
        requirements.save(update_fields=('catalogue_selections',))

        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)

        line = next(row for row in result['production_item_costs'] if row['item_id'] == str(voice.pk))
        self.assertEqual(line['cost_status'], 'priced')
        self.assertEqual(line['estimated_cost'], '0.60')
        voice_stage = next(row for row in result['production_stages']
            if row['stage_id'] == 'voice_audio_production')
        self.assertEqual(voice_stage['total_stage_cost'], '0.60')

    def test_editing_usage_returns_positive_item_and_stage_cost(self):
        specialty = Specialty.objects.get(slug='editing-finishing')
        provider = Provider.objects.create(name='Editing Cost Provider', slug='editing-cost-provider')
        provider.specialties.add(specialty)
        offering = ProviderOffering.objects.create(provider=provider, name='Editing API',
            slug='editing-cost-api', offering_type='api')
        offering.specialties.add(specialty)
        tool = ProductionTool.objects.create(provider=provider, offering=offering,
            name='Dubbing service', slug='editing-dubbing-service',
            kind=ProductionTool.Kind.METERED_SERVICE, activities=['dubbing'],
            production_stages=['editing_finishing'], calculator_types=['talking_flyer'])
        price = ProductionToolPricing.objects.create(tool=tool, name='Source minute dubbing',
            cost_type=ProductionToolPricing.CostType.USAGE,
            method=ProductionToolPricing.Method.PER_UNIT, rate=Decimal('0.33'),
            currency='USD', unit='source_audio_minute',
            effective_from=timezone.now()-timedelta(days=1),
            verification_status=ProductionToolPricing.Verification.TESTED,
            evidence_description='Synthetic editing usage fixture', checked_at=timezone.now())

        payload = self.customer_payload()
        payload['tools'] = [{
            'stage_id': 'editing_finishing',
            'tool_id': str(tool.pk),
            'provider_id': str(provider.pk),
            'offering_id': str(offering.pk),
            'activities': ['dubbing'],
            'usage_pricing_id': str(price.pk),
            'usage_quantity': '2',
        }]

        result, _ = estimate_production_cost(payload, save_snapshot=False)
        tool_line = next(row for row in result['production_tool_costs']
                         if row['tool_id'] == str(tool.pk))
        self.assertEqual(tool_line['known_cost'], '0.66')
        editing_stage = next(row for row in result['production_stages']
                             if row['stage_id'] == 'editing_finishing')
        self.assertEqual(editing_stage['total_stage_cost'], '0.66')

    def test_subcent_voice_usage_preserves_exact_item_and_stage_costs(self):
        voice_specialty = Specialty.objects.get(slug='voice-narration')
        provider = Provider.objects.create(name='Character Metering Provider', slug='character-metering-provider')
        provider.specialties.add(voice_specialty)
        offering = ProviderOffering.objects.create(provider=provider, name='Character Metering API',
            slug='character-metering-api', offering_type='api')
        offering.specialties.add(voice_specialty)
        tool = ProductionTool.objects.create(provider=provider, offering=offering,
            name='Speech synthesis', slug='character-metering-tts', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['voice_narration'], production_stages=['voice_audio_production'],
            calculator_types=['talking_flyer'])
        price = ProductionToolPricing.objects.create(tool=tool, name='Per 1,000 characters',
            cost_type=ProductionToolPricing.CostType.USAGE,
            method=ProductionToolPricing.Method.PER_1000_UNITS, rate=Decimal('0.05'),
            currency='USD', unit='characters', effective_from=timezone.now()-timedelta(days=1))
        requirements = TalkingFlyerProductionRequirements.objects.create()
        voice = FlyerVoice.objects.create(requirements=requirements, name='Short narration',
            kind='narration', method='new-text-to-speech')
        requirements.catalogue_selections = {f'voices:{voice.pk}': {
            'entity_type': 'tool', 'entity_id': str(tool.pk), 'provider_id': str(provider.pk),
            'offering_id': str(offering.pk), 'pricing_record_id': str(price.pk),
            'assumptions': {'quantity': '2', 'billable_quantity': '2',
                'billing_unit': 'characters', 'quantity_source': 'user_estimate'}}}
        requirements.save(update_fields=('catalogue_selections',))

        result, _ = estimate_production_cost(self.customer_payload(), save_snapshot=False,
            talking_flyer_requirements=requirements)

        line = next(row for row in result['production_item_costs'] if row['item_id'] == str(voice.pk))
        self.assertEqual(line['estimated_cost'], '0.00')
        self.assertEqual(line['estimated_cost_exact'], '0.0001')
        voice_stage = next(row for row in result['production_stages']
            if row['stage_id'] == 'voice_audio_production')
        self.assertEqual(voice_stage['total_stage_cost'], '0.00')
        self.assertEqual(voice_stage['total_stage_cost_exact'], '0.0001')
        self.assertEqual(result['commercial']['total_estimated_production_cost_exact'], '0.5001')

    def test_save_prepare_embeds_item_resolution_in_resolved_snapshot(self):
        image = Specialty.objects.get(slug='image-visual-asset-creation')
        self.provider.specialties.add(image)
        offering = ProviderOffering.objects.create(provider=self.provider, name='Snapshot asset suite',
            slug='snapshot-asset-suite', offering_type='software')
        offering.specialties.add(image)
        tool = ProductionTool.objects.create(provider=self.provider, offering=offering, name='Snapshot editor',
            slug='snapshot-editor', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['visual_assets'], production_stages=['image_visual_assets'])
        payload = self.customer_payload()
        payload['production_requirements'] = {'characters': [], 'scenes': [], 'voices': [],
            'assets': [{'id': 'd1000000-0000-4000-8000-000000000001', 'name': 'Snapshot asset'}], 'audio': [],
            'catalogue_selections': {'assets:d1000000-0000-4000-8000-000000000001': {
                'entity_type': 'tool', 'entity_id': str(tool.pk), 'provider_id': str(self.provider.pk),
                'offering_id': str(offering.pk)}}}
        response = self.client.post(reverse('calculators:talking-flyer-save-prepare'),
            data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        pending = self.client.session['pending_talking_flyer_inputs']['inputs']
        resolved = pending['resolved_snapshot']['production_item_costs']
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0]['item_id'], 'd1000000-0000-4000-8000-000000000001')
        self.assertEqual(resolved[0]['resolution_status'], 'incomplete')
        self.assertIn('No effective production-tool price', resolved[0]['incomplete_reason'])
        estimate_result = self.client.session['pending_talking_flyer_inputs']['result']
        item_lines = estimate_result['production_item_costs']
        self.assertEqual(item_lines[0]['cost_status'], 'incomplete')
        self.assertIsNone(estimate_result['commercial']['total_estimated_production_cost'])
        self.assertTrue(any('no reliable item-level amount' in text for text in estimate_result['missing_information']))
        preview = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(preview.status_code, 422, preview.content.decode())
        preview_data = preview.json()
        self.assertEqual(preview_data['production_item_costs'][0]['cost_status'], 'incomplete')
        visual_stage = next(stage for stage in preview_data['production_stages'] if stage['stage_id'] == 'image_visual_assets')
        self.assertIsNone(visual_stage['total_stage_cost'])
        self.assertTrue(any('no reliable item-level amount' in text for text in preview_data['missing_information']))
