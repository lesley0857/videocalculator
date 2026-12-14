import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.pricing.contracts import validate_video_generation_contract
from apps.pricing.models import CostEstimate, CreditPackage, ModelPricing, ProductionTool, ProductionToolPricing
from apps.video_registry.models import AccessRoute, Capability, Evidence, Provider, ProviderOffering, Specialty, VideoModel, Workflow
from apps.workspace.models import Project


class VideoGenerationCustomerTests(TestCase):
    def setUp(self):
        now = timezone.now()
        self.specialty = Specialty.objects.get(slug='video-generation-animation')
        self.provider = Provider.objects.create(name='Customer Video Studio', slug='customer-video-studio', website_url='https://video.example.test')
        self.provider.specialties.add(self.specialty)
        self.offering = ProviderOffering.objects.create(provider=self.provider, name='Direct API', slug='direct-api', offering_type='api')
        self.offering.specialties.add(self.specialty)
        self.workflow = Workflow.objects.get(slug='text-to-video')
        self.model = VideoModel.objects.create(provider=self.provider, name='Customer Video Model', slug='customer-video-model', version='v1')
        self.model.workflows.add(self.workflow)
        self.model.offerings.add(self.offering)
        self.route = AccessRoute.objects.create(offering=self.offering, name='API usage', route_type='api', pricing_method='per_use')
        self.route.video_models.add(self.model)
        self.price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow, access_route=self.route,
            method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.50'), unit=ModelPricing.Unit.GENERATION,
            currency='USD', effective_from=now - timedelta(days=1), verification_status=ModelPricing.Verification.TESTED,
            evidence_description='Synthetic test fixture', checked_at=now)
        self.user = get_user_model().objects.create_user(email='video-generation-customer@example.test', password='safe-password')
        self.project = Project.objects.create(owner=self.user, name='Video project')

    def payload(self):
        return {'calculator_type': 'video_generation', 'output_currency': 'USD', 'project_id': str(self.project.pk),
            'markup_percentage': '25', 'components': [{'video_model_id': str(self.model.pk), 'workflow_slug': self.workflow.slug,
                'specialty_slug': self.specialty.slug, 'provider_id': str(self.provider.pk), 'offering_id': str(self.offering.pk),
                'access_route_id': str(self.route.pk), 'pricing_record_id': str(self.price.pk), 'configuration': {},
                'generation_requests': 2, 'clip_count': 2, 'duration_seconds': '5'}],
            'operations': [], 'tools': [], 'overheads': [],
            'production': {'desired_final_duration_seconds': '30', 'expected_usable_duration_seconds': '8'},
            'video_generation': {'schema_version': 1, 'title': 'Launch story', 'video_brief': 'Introduce a new product to small businesses.',
                'purpose': 'Product awareness', 'target_audience': 'Small business owners', 'destination_platform': 'Website',
                'aspect_ratio': '16:9', 'output_resolution': '1080p', 'target_finished_duration_seconds': '30',
                'visual_style': 'Warm documentary', 'production_instructions': 'Keep claims factual.',
                'script_preparation_method': 'self_written', 'tone': '', 'narrative_direction': '',
                'script_directions': 'Friendly delivery.', 'script': 'A better way to work.', 'scriptwriting_tool_id': None,
                'scenes': [{'sequence': 1, 'title': 'Opening', 'description': 'Show a busy shop.', 'visual_direction': 'Morning light',
                    'camera_direction': 'Slow push in', 'generation_prompt': 'Small shop opening at sunrise', 'planned_duration_seconds': '6',
                    'required_visual_assets': 'Shop sign', 'required_voice_audio': 'Voiceover', 'production_notes': 'No brand marks'},
                    {'sequence': 2, 'title': 'Product', 'description': 'Reveal the product.', 'planned_duration_seconds': '4'}]}}

    def test_customer_entry_points_and_external_script_scene_workflow_render(self):
        for url in (reverse('calculators:video-generation'), reverse('home'), reverse('products:list'), reverse('calculators:index')):
            with self.subTest(url=url): self.assertEqual(self.client.get(url).status_code, 200)
        page = self.client.get(reverse('calculators:video-generation'))
        for text in ('Video Generation Calculator', 'external AI assistant', 'Prepare external prompt', 'Copy prompt',
                     'Plan scenes', 'Add scene'):
            self.assertContains(page, text)
        self.assertContains(page, 'vg-primary-specialty')
        self.assertContains(page, 'video-generation-animation')
        self.assertContains(page, 'scriptwriting-creative-development')

    def test_catalogue_cascade_and_server_estimate_persistence_and_reuse(self):
        providers = self.client.get(reverse('video_registry:specialty-providers', args=[self.specialty.slug]))
        self.assertEqual(providers.status_code, 200)
        self.assertEqual(providers.json()['results'][0]['slug'], self.provider.slug)
        qs = {'specialty': self.specialty.slug, 'provider': self.provider.slug}
        offering = self.client.get(reverse('video_registry:offering-list'), qs)
        self.assertEqual(offering.json()['results'][0]['id'], str(self.offering.pk))
        qs = {'specialty': self.specialty.slug, 'provider': self.provider.slug,
              'offering': str(self.offering.pk), 'access_route': str(self.route.pk)}
        models = self.client.get(reverse('video_registry:model-list'), qs)
        self.assertEqual(models.json()['results'][0]['version'], 'v1')

    def test_third_party_api_route_keeps_origin_model_and_route_specific_price(self):
        origin = Provider.objects.create(name='Origin Model Company', slug='origin-model-company')
        origin.specialties.add(self.specialty)
        aggregator = Provider.objects.create(name='Aggregator Platform', slug='aggregator-platform')
        aggregator.specialties.add(self.specialty)
        offering = ProviderOffering.objects.create(provider=aggregator, name='Aggregator API', slug='aggregator-api',
            offering_type=ProviderOffering.OfferingType.API)
        offering.specialties.add(self.specialty)
        model = VideoModel.objects.create(provider=origin, name='Origin Model', slug='origin-model', version='api-v1')
        model.workflows.add(self.workflow)
        model.offerings.add(offering)
        route = AccessRoute.objects.create(offering=offering, name='Aggregator pay-as-you-go',
            route_type=AccessRoute.RouteType.API, pricing_method=AccessRoute.PricingMethod.PER_USE)
        route.video_models.add(model)
        price = ModelPricing.objects.create(video_model=model, workflow=self.workflow, access_route=route,
            method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.25'), unit=ModelPricing.Unit.GENERATION,
            currency='USD', effective_from=timezone.now() - timedelta(days=1),
            verification_status=ModelPricing.Verification.TESTED, evidence_description='Route-specific test price.',
            checked_at=timezone.now())
        model_list = self.client.get(reverse('video_registry:model-list'), {'workflow': self.workflow.slug,
            'specialty': self.specialty.slug, 'provider': aggregator.slug, 'offering': str(offering.pk), 'access_route': str(route.pk)})
        self.assertEqual(model_list.status_code, 200)
        self.assertEqual(model_list.json()['results'][0]['provider']['slug'], origin.slug)
        payload = self.payload()
        payload.pop('project_id')
        payload['components'] = [{'video_model_id': str(model.pk), 'workflow_slug': self.workflow.slug,
            'specialty_slug': self.specialty.slug, 'provider_id': str(aggregator.pk), 'offering_id': str(offering.pk),
            'access_route_id': str(route.pk), 'pricing_record_id': str(price.pk), 'configuration': {},
            'generation_requests': 2, 'clip_count': 2, 'duration_seconds': '5'}]
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        line = response.json()['model_costs'][0]
        self.assertEqual(line['access_route']['id'], str(route.pk))
        self.assertEqual(Decimal(line['known_cost']), Decimal('0.50'))

        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(self.payload()), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        saved = CostEstimate.objects.get(pk=response.json()['estimate_id'])
        self.assertEqual(saved.calculator_type, CostEstimate.CalculatorType.VIDEO_GENERATION)
        self.assertEqual(saved.result['summary']['billable_generated_seconds'], '10')
        self.assertEqual(saved.inputs['video_generation']['total_planned_scene_duration_seconds'], '10')
        self.assertEqual(saved.inputs['video_generation']['scenes'][0]['camera_direction'], 'Slow push in')
        reuse = self.client.get(reverse('calculators:video-generation') + f'?from={saved.pk}')
        self.assertEqual(reuse.status_code, 200)
        self.assertContains(reuse, 'Reusing saved estimate')
        self.assertContains(reuse, 'A better way to work.')
        self.assertEqual(self.client.get(reverse('workspace:estimate-detail', args=[saved.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse('workspace:estimate-detail', args=[saved.pk])), 'Reuse this brief and scene plan')

    def test_runway_seedance_reference_calculations_and_per_generation_minimum(self):
        runway = Provider.objects.create(name='Runway', slug='runway-audit')
        runway.specialties.add(self.specialty)
        offering = ProviderOffering.objects.create(provider=runway, name='Runway Dev', slug='runway-dev-audit',
            offering_type=ProviderOffering.OfferingType.API)
        offering.specialties.add(self.specialty)
        route = AccessRoute.objects.create(offering=offering, name='Runway Dev credits',
            route_type=AccessRoute.RouteType.API, pricing_method=AccessRoute.PricingMethod.CREDITS)
        self.model.offerings.add(offering); route.video_models.add(self.model)
        formula = {'schema_version': 1, 'minimum_charge': '80', 'minimum_charge_per_attempt': True,
            'components': [
                {'key': 'output_video', 'quantity_key': 'generated_seconds', 'unit': 'second', 'rate': '30', 'per_attempt': True},
                {'key': 'input_reference_video', 'quantity_key': 'input_reference_video_seconds', 'unit': 'second',
                 'rate': '15', 'maximum_quantity': '30', 'cap_quantity': True, 'optional': True, 'per_attempt': True},
            ]}
        price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow, access_route=route,
            method=ModelPricing.Method.FORMULA, rate=None, unit=ModelPricing.Unit.FORMULA, currency='CRD',
            formula_spec=formula, effective_from=timezone.now() - timedelta(days=1),
            verification_status=ModelPricing.Verification.TESTED, evidence_description='Official Runway reference test.', checked_at=timezone.now())
        CreditPackage.objects.create(provider=runway, name='Single credit valuation', credit_quantity=Decimal('1'),
            price=Decimal('0.01'), currency='USD', effective_from=timezone.now() - timedelta(days=1),
            verification_status='officially_documented', source_url='https://docs.dev.runwayml.com/guides/pricing/', checked_at=timezone.now())
        self.client.force_login(self.user)

        def estimate(*, durations, input_seconds=None):
            payload = self.payload()
            payload['video_generation']['scenes'] = [
                {**payload['video_generation']['scenes'][index], 'sequence': index + 1,
                 'planned_duration_seconds': str(seconds), 'expected_generated_duration_seconds': None}
                for index, seconds in enumerate(durations)
            ]
            payload['production']['expected_usable_duration_seconds'] = str(sum(durations, Decimal('0')))
            component = payload['components'][0]
            component.update({'provider_id': str(runway.pk), 'offering_id': str(offering.pk),
                'access_route_id': str(route.pk), 'pricing_record_id': str(price.pk),
                'scene_sequences': list(range(1, len(durations) + 1)), 'generation_requests': len(durations),
                'clip_count': len(durations), 'duration_seconds': str(sum(durations, Decimal('0')) / len(durations)),
                'billing_quantities': ({'input_reference_video_seconds': str(input_seconds)} if input_seconds is not None else {})})
            response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
            self.assertEqual(response.status_code, 200, response.content.decode())
            return response.json()['model_costs'][0]

        output_only = estimate(durations=[Decimal('5')])
        self.assertEqual(Decimal(output_only['credits_consumed']), Decimal('150'))
        self.assertEqual(Decimal(output_only['known_cost']), Decimal('1.50'))
        output_and_input = estimate(durations=[Decimal('5')], input_seconds=Decimal('10'))
        self.assertEqual(Decimal(output_and_input['credits_consumed']), Decimal('300'))
        self.assertEqual(Decimal(output_and_input['known_cost']), Decimal('3.00'))
        two_short_generations = estimate(durations=[Decimal('1'), Decimal('1')])
        self.assertEqual(Decimal(two_short_generations['credits_consumed']), Decimal('160'))
        self.assertEqual(Decimal(two_short_generations['known_cost']), Decimal('1.60'))
        self.assertEqual(two_short_generations['billing_quantities']['generated_seconds'], '1')
        saved = CostEstimate.objects.filter(owner=self.user, project=self.project).order_by('created_at').first()
        saved_inputs, saved_result = saved.inputs.copy(), saved.result.copy()
        price.is_active = False; price.save()
        historical = self.client.get(reverse('pricing:estimate-detail', args=[saved.pk])).json()
        self.assertEqual(historical['input_snapshot'], saved_inputs)
        self.assertEqual(historical['result_snapshot'], saved_result)
        self.assertEqual(saved_inputs['resolved_snapshot']['components'][0]['pricing']['formula_spec']['schema_version'], 1)

    def test_video_contract_preserves_scene_fields_and_rejects_invalid_or_inapplicable_script_tool(self):
        payload = self.payload()['video_generation']
        result = validate_video_generation_contract(payload, [])
        self.assertEqual(result['total_planned_scene_duration_seconds'], '10')
        self.assertEqual(result['scenes'][0]['visual_direction'], 'Morning light')
        self.assertEqual(result['target_finished_duration_seconds'], '30')
        payload['script_preparation_method'] = 'ai_assisted'
        payload['scriptwriting_tool_id'] = 'tool-1'
        with self.assertRaisesRegex(ValueError, 'priced scriptwriting tool'):
            validate_video_generation_contract(payload, [])
        payload['script_preparation_method'] = 'self_written'
        with self.assertRaisesRegex(ValueError, 'cannot select'):
            validate_video_generation_contract(payload, [{'tool_id': 'tool-1'}])
        invalid = self.payload()['video_generation']
        invalid['scenes'][1]['sequence'] = 3
        with self.assertRaisesRegex(ValueError, 'consecutive'):
            validate_video_generation_contract(invalid, [])

    def test_optional_script_and_scene_generation_choices_are_preserved(self):
        payload = self.payload()['video_generation']
        payload['script_preparation_method'] = 'none'
        payload['script'] = ''
        payload['scenes'][0].update({'generation_method': 'ai_video', 'expected_generated_duration_seconds': '3',
                                     'reference_image_url': 'https://assets.example.test/reference.png'})
        payload['scenes'][1]['generation_method'] = 'existing_assets'
        payload['visual_asset_approach'] = 'existing'
        payload['visual_asset_quantity'] = '2'
        payload['audio_approach'] = 'native_model'
        payload['music_approach'] = 'existing'
        result = validate_video_generation_contract(payload, [])
        self.assertEqual(result['script'], '')
        self.assertEqual(result['script_preparation_method'], 'none')
        self.assertEqual(result['total_planned_scene_duration_seconds'], '10')
        self.assertEqual(result['total_expected_generated_duration_seconds'], '3')
        self.assertEqual(result['scenes'][0]['reference_image_url'], 'https://assets.example.test/reference.png')
        self.assertEqual(result['scenes'][1]['generation_method'], 'existing_assets')
        self.assertEqual(result['visual_asset_quantity'], '2')
        self.assertEqual(result['audio_approach'], 'native_model')
        self.assertEqual(result['music_approach'], 'existing')

    def test_only_ai_video_scenes_are_assigned_and_costed(self):
        payload = self.payload()
        payload['video_generation']['scenes'][0]['expected_generated_duration_seconds'] = '3'
        payload['video_generation']['scenes'][1]['expected_generated_duration_seconds'] = '4'
        payload['video_generation']['scenes'][1]['generation_method'] = 'existing_assets'
        payload['production']['expected_usable_duration_seconds'] = '3'
        component = payload['components'][0]
        component.update({'scene_sequences': [1], 'clip_count': 1, 'generation_requests': 2, 'duration_seconds': '3',
                          'retry_method': 'percentage', 'retry_percentage': '50', 'retry_allowance': 1})
        self.price.failed_attempt_billing = ModelPricing.FailedAttemptBilling.BILLABLE
        self.price.save()
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(response.json()['summary']['billable_generated_seconds'], '6')
        self.assertEqual(response.json()['summary']['generation_requests'], 2)
        self.assertEqual(response.json()['model_costs'][0]['scene_sequences'], [1])
        self.assertEqual(response.json()['model_costs'][0]['billable_attempts'], 3)
        self.assertEqual(Decimal(response.json()['model_costs'][0]['known_cost']), Decimal('1.50'))
        saved = CostEstimate.objects.get(pk=response.json()['estimate_id'])
        self.assertEqual(saved.inputs['video_generation']['total_planned_scene_duration_seconds'], '10')
        self.assertEqual(saved.inputs['video_generation']['scenes'][1]['generation_method'], 'existing_assets')
        self.assertEqual(saved.inputs['components'][0]['retry_percentage'], '50')

    def test_different_scenes_use_independent_models_and_model_specific_billing(self):
        second_model = VideoModel.objects.create(provider=self.provider, name='Second Video Model', slug='second-video-model', version='v2')
        second_model.workflows.add(self.workflow); second_model.offerings.add(self.offering); self.route.video_models.add(second_model)
        second_price = ModelPricing.objects.create(video_model=second_model, workflow=self.workflow, access_route=self.route,
            method=ModelPricing.Method.PER_SECOND, rate=Decimal('0.10'), unit=ModelPricing.Unit.SECOND,
            minimum_billable_seconds=Decimal('5'), billing_increment_seconds=Decimal('2'), currency='USD',
            effective_from=timezone.now() - timedelta(days=1), verification_status=ModelPricing.Verification.TESTED,
            evidence_description='Synthetic test fixture', checked_at=timezone.now())
        payload = self.payload()
        payload['video_generation']['scenes'][0]['expected_generated_duration_seconds'] = '3'
        payload['video_generation']['scenes'][1]['expected_generated_duration_seconds'] = '4'
        payload['components'][0].update({'scene_sequences': [1], 'clip_count': 1, 'generation_requests': 2, 'duration_seconds': '3'})
        payload['components'].append({**payload['components'][0], 'video_model_id': str(second_model.pk),
            'pricing_record_id': str(second_price.pk), 'scene_sequences': [2], 'generation_requests': 1,
            'clip_count': 1, 'duration_seconds': '4', 'retry_method': 'none', 'retry_allowance': 0})
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        lines = response.json()['model_costs']
        self.assertEqual(lines[0]['scene_sequences'], [1]); self.assertEqual(lines[0]['pricing_method'], 'fixed_generation')
        self.assertEqual(lines[1]['scene_sequences'], [2]); self.assertEqual(lines[1]['pricing_method'], 'per_second')
        self.assertEqual(lines[1]['base_units'], '6.000')
        self.assertEqual(Decimal(lines[1]['known_cost']), Decimal('0.60'))
        self.assertEqual(response.json()['summary']['billable_generated_seconds'], '10')

    def test_verified_incompatible_requirement_is_rejected_and_unknown_is_reported(self):
        self.client.force_login(self.user)
        unknown_payload = self.payload()
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(unknown_payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertTrue(any('aspect ratio support is not recorded' in warning for warning in response.json()['warnings']))
        capability = Capability.objects.create(model=self.model, workflow=self.workflow, key='aspect_ratio', label='Aspect ratio',
            status=Capability.Status.NOT_SUPPORTED)
        payload = self.payload()
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('does not support the requested aspect ratio', response.json()['error'])

    def test_native_audio_selection_is_checked_against_verified_model_capability(self):
        capability = Capability.objects.create(model=self.model, workflow=self.workflow, key='native_audio', label='Native audio',
            status=Capability.Status.NOT_SUPPORTED)
        payload = self.payload(); payload['video_generation']['audio_approach'] = 'native_model'
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('does not support native generated audio', response.json()['error'])

    def test_anonymous_estimate_never_persists_or_accepts_project_identity(self):
        self.client.logout()
        payload = self.payload(); payload.pop('project_id')
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertNotIn('estimate_id', response.json())
        self.assertEqual(CostEstimate.objects.count(), 0)
        payload['project_id'] = str(self.project.pk)
        self.assertEqual(self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json').status_code, 401)

    def test_only_verified_model_configuration_is_selectable_and_server_enforced(self):
        capability = Capability.objects.create(model=self.model, workflow=self.workflow, key='resolution', label='Resolution',
            status=Capability.Status.SUPPORTED, input_type=Capability.InputType.SELECT, allowed_values=['720p', '1080p'])
        Evidence.objects.create(model=self.model, capability=capability, classification=Evidence.Classification.OFFICIAL,
            source_url='https://video.example.test/docs', source_title='Model options', verified_at=timezone.now(), status=Evidence.Status.CURRENT)
        detail = self.client.get(reverse('video_registry:model-capabilities', args=[self.provider.slug, self.model.slug]), {'version': self.model.version})
        self.assertEqual(detail.status_code, 200)
        option = next(item for item in detail.json()['capabilities'] if item['key'] == 'resolution')
        self.assertTrue(option['configuration']['selectable'])
        self.assertEqual(option['configuration']['allowed_values'], ['720p', '1080p'])
        self.client.force_login(self.user)
        payload = self.payload(); payload['components'][0]['configuration'] = {'resolution': '16k'}
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('verified allowed values', response.json()['error'])

    def test_target_finished_duration_cannot_disagree_with_shared_cost_assumptions(self):
        payload = self.payload(); payload['video_generation']['target_finished_duration_seconds'] = '45'
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('must match', response.json()['error'])

    def test_external_ai_scriptwriting_tool_is_optional_priced_and_not_called_by_platform(self):
        specialty = Specialty.objects.get(slug='scriptwriting-creative-development')
        provider = Provider.objects.create(name='Configured Writing Service', slug='configured-writing-service', website_url='https://writer.example.test')
        provider.specialties.add(specialty)
        offering = ProviderOffering.objects.create(provider=provider, name='Writing subscription', slug='writing-subscription')
        offering.specialties.add(specialty)
        tool = ProductionTool.objects.create(provider=provider, offering=offering, name='Configured writing tool',
            slug='configured-writing-tool', kind=ProductionTool.Kind.METERED_SERVICE, activities=['script'])
        price = ProductionToolPricing.objects.create(tool=tool, name='Per project', cost_type=ProductionToolPricing.CostType.USAGE,
            method=ProductionToolPricing.Method.FIXED_PROJECT, rate=Decimal('0.25'), currency='USD',
            effective_from=timezone.now() - timedelta(days=1))
        payload = self.payload(); payload['video_generation']['script_preparation_method'] = 'ai_assisted'
        payload['video_generation']['scriptwriting_tool_id'] = str(tool.pk)
        payload['tools'] = [{'tool_id': str(tool.pk), 'provider_id': str(provider.pk), 'offering_id': str(offering.pk),
            'specialty_slug': specialty.slug, 'activities': ['script'], 'usage_pricing_id': str(price.pk),
            'usage_quantity': '1', 'included_allowance_remaining': '0'}]
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertEqual(response.json()['commercial']['production_tool_cost'], '0.25')
        self.assertEqual(response.json()['calculator_type'], 'video_generation')
        self.assertContains(self.client.get(reverse('calculators:video-generation')), 'does not call an AI service')

    def test_unpriced_ai_script_tool_requires_and_accepts_explicit_manual_stage_cost(self):
        specialty = Specialty.objects.get(slug='scriptwriting-creative-development')
        provider = Provider.objects.create(name='Manual Writing Service', slug='manual-writing-service')
        provider.specialties.add(specialty)
        offering = ProviderOffering.objects.create(provider=provider, name='Writing API', slug='writing-api',
            offering_type=ProviderOffering.OfferingType.API)
        offering.specialties.add(specialty)
        tool = ProductionTool.objects.create(provider=provider, offering=offering, name='Manual-priced writing model',
            slug='manual-priced-writing-model', kind=ProductionTool.Kind.METERED_SERVICE, activities=['script'],
            production_stages=['script_creative_development'])
        payload = self.payload(); payload['video_generation']['script_preparation_method'] = 'ai_assisted'
        payload['video_generation']['scriptwriting_tool_id'] = str(tool.pk)
        payload['tools'] = [{'tool_id': str(tool.pk), 'provider_id': str(provider.pk), 'offering_id': str(offering.pk),
            'specialty_slug': specialty.slug, 'activities': ['script'], 'stage_id': 'script_creative_development'}]
        payload['production_stages'] = [
            {'stage_id': 'script_creative_development', 'selection_mode': 'tool',
                'expenses': [{'name': 'Script API usage', 'amount': '12.50', 'provider': provider.name,
                    'product': 'Claude Sonnet 4.6', 'quantity': '8000', 'billing_unit': 'tokens',
                    'pricing_assumption': 'Manual estimate from expected prompt and completion tokens'}]},
            {'stage_id': 'video_generation_animation', 'selection_mode': 'tool'},
        ]
        self.client.force_login(self.user)
        response = self.client.post(reverse('pricing:estimate'), data=json.dumps(payload), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content.decode())
        result = response.json()
        self.assertEqual(result['production_stages'][0]['additional_expenses'][0]['amount'], '12.50')
        self.assertTrue(result['production_tool_costs'][0]['manual_stage_estimate'])
        saved = CostEstimate.objects.get(pk=result['estimate_id'])
        expense = saved.inputs['resolved_snapshot']['production_stages'][0]['expenses'][0]
        self.assertEqual(expense['provider'], provider.name)
        self.assertEqual(expense['product'], 'Claude Sonnet 4.6')
