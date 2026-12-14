import json
from io import StringIO
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.pricing.models import ModelPricing, ProductionTool, ProductionToolPricing
from apps.video_registry.models import AccessRoute, Provider, ProviderOffering, Specialty, VideoModel, Workflow


class StageCatalogueApiTests(TestCase):
    def setUp(self):
        self.provider = Provider.objects.create(name='Stage Provider', slug='stage-provider')
        self.offering = ProviderOffering.objects.create(provider=self.provider, name='Stage API', slug='stage-api',
            offering_type=ProviderOffering.OfferingType.API)
        self.specialty, _ = Specialty.objects.get_or_create(
            name='Image and visual asset creation', slug='image-visual-asset-creation')
        self.offering.specialties.add(self.specialty)
        self.model = VideoModel.objects.create(provider=self.provider, name='Script Model', slug='script-model', version='v1',
            production_stages=['script_creative_development'])
        self.model.offerings.add(self.offering)
        self.workflow, _ = Workflow.objects.get_or_create(name='Text generation', slug='text-generation')
        self.model.workflows.add(self.workflow)
        self.tool = ProductionTool.objects.create(provider=self.provider, offering=self.offering, name='Manual-price editor',
            slug='manual-price-editor', kind=ProductionTool.Kind.SUBSCRIPTION, activities=['script'],
            production_stages=['script_creative_development'])

    def test_stage_catalogue_returns_database_records_and_marks_missing_prices(self):
        response = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'talking_flyer', 'stage_id': 'script_creative_development'})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['coverage_status'], 'configured')
        self.assertEqual([row['id'] for row in data['tools']], [str(self.tool.pk)])
        self.assertEqual(data['tools'][0]['pricing_status'], 'missing')
        self.assertEqual([row['id'] for row in data['models']], [str(self.model.pk)])
        self.assertEqual(data['models'][0]['pricing_status'], 'missing')

    def test_stage_catalogue_does_not_return_another_stages_records(self):
        response = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'video_generation', 'stage_id': 'editing_finishing'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['coverage_status'], 'missing')

    def test_model_registry_filter_accepts_stage_and_validates_it(self):
        response = self.client.get(reverse('video_registry:model-list'), {'stage': 'script_creative_development'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['id'] for row in response.json()['results']], [str(self.model.pk)])
        self.assertEqual(self.client.get(reverse('video_registry:model-list'), {'stage': 'bogus'}).status_code, 400)

    def test_stage_catalogue_requires_known_calculator_and_stage(self):
        url = reverse('pricing:stage-catalogue')
        self.assertEqual(self.client.get(url, {'calculator_type': 'unknown', 'stage_id': 'editing_finishing'}).status_code, 400)
        self.assertEqual(self.client.get(url, {'calculator_type': 'talking_flyer', 'stage_id': 'summary'}).status_code, 400)

    def test_catalogue_respects_calculator_type_mapping(self):
        video_only = VideoModel.objects.create(provider=self.provider, name='Video-only model', slug='video-only', version='v1',
            production_stages=['script_creative_development'], calculator_types=['video_generation'])
        talking = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'talking_flyer', 'stage_id': 'script_creative_development'}).json()
        video = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'video_generation', 'stage_id': 'script_creative_development'}).json()
        self.assertNotIn(str(video_only.pk), [row['id'] for row in talking['models']])
        self.assertIn(str(video_only.pk), [row['id'] for row in video['models']])

    def test_stage_catalogue_exposes_selectable_price_record_and_route_details(self):
        now = timezone.now()
        tool_price = ProductionToolPricing.objects.create(tool=self.tool, name='Per script',
            cost_type=ProductionToolPricing.CostType.USAGE, method=ProductionToolPricing.Method.PER_UNIT,
            rate=Decimal('0.25'), currency='USD', unit='script', effective_from=now-timedelta(days=1),
            verification_status=ProductionToolPricing.Verification.UNVERIFIED)
        route = AccessRoute.objects.create(offering=self.offering, name='Direct API',
            route_type=AccessRoute.RouteType.API, pricing_method=AccessRoute.PricingMethod.PER_USE)
        route.video_models.add(self.model)
        self.model.save()
        model_price = ModelPricing.objects.create(video_model=self.model, access_route=route,
            method=ModelPricing.Method.FIXED_GENERATION, rate=Decimal('0.10'),
            unit=ModelPricing.Unit.GENERATION, currency='USD', effective_from=now-timedelta(days=1),
            verification_status=ModelPricing.Verification.UNVERIFIED)

        data = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'talking_flyer', 'stage_id': 'script_creative_development'}).json()
        tool = next(row for row in data['tools'] if row['id'] == str(self.tool.pk))
        model = next(row for row in data['models'] if row['id'] == str(self.model.pk))
        self.assertEqual(tool['pricing'][0]['id'], str(tool_price.pk))
        self.assertEqual(model['routes'][0]['id'], str(route.pk))
        self.assertEqual(model['pricing'][0]['id'], str(model_price.pk))
        self.assertEqual(model['pricing'][0]['access_route']['id'], str(route.pk))
        self.assertIn(self.offering.specialties.first().slug, model['routes'][0]['specialties'])


class ImageAssetComparisonApiTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.specialty, _ = Specialty.objects.get_or_create(
            name='Image and visual asset creation', slug='image-visual-asset-creation')
        self.provider = Provider.objects.create(name='Image Provider', slug='image-provider')
        self.provider.specialties.add(self.specialty)
        self.offering = ProviderOffering.objects.create(provider=self.provider, name='Image API',
            slug='image-api', offering_type=ProviderOffering.OfferingType.API)
        self.offering.specialties.add(self.specialty)
        self.workflow, _ = Workflow.objects.get_or_create(name='Image generation', slug='image-generation')
        self.model = VideoModel.objects.create(provider=self.provider, name='Image Model',
            slug='image-model', version='v1', production_stages=['image_visual_assets'])
        self.model.offerings.add(self.offering)
        self.model.workflows.add(self.workflow)
        self.route = AccessRoute.objects.create(offering=self.offering, name='Direct API',
            route_type=AccessRoute.RouteType.API, pricing_method=AccessRoute.PricingMethod.PER_USE)
        self.route.video_models.add(self.model)
        self.price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow,
            access_route=self.route, method=ModelPricing.Method.FIXED_GENERATION,
            rate=Decimal('0.25'), unit=ModelPricing.Unit.GENERATION, currency='USD',
            effective_from=self.now-timedelta(days=1))
        self.url = reverse('pricing:image-asset-comparison')

    def _compare(self, **overrides):
        payload = {'quantity': 2, 'variations': 1, 'sourcing_method': 'ai_generated',
            'quality': 'standard', 'resolution': '1024x1024', 'aspect_ratio': '1:1',
            'output_currency': 'USD', **overrides}
        return self.client.post(self.url, data=json.dumps(payload), content_type='application/json')

    def test_comparison_uses_server_price_and_requested_output_count(self):
        response = self._compare()
        self.assertEqual(response.status_code, 200, response.content.decode())
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(self.price.pk))
        self.assertEqual(option['image_count'], 3)
        self.assertEqual(option['estimated_total'], '0.75')
        self.assertEqual(option['estimated_currency'], 'USD')
        self.assertEqual(option['access_route_id'], str(self.route.pk))
        self.assertEqual(option['offering_name'], self.offering.name)
        self.assertEqual(option['route_type'], AccessRoute.RouteType.API)
        self.assertEqual(option['route_pricing_method'], AccessRoute.PricingMethod.PER_USE)

    def test_configuration_scoped_price_is_unavailable_for_other_configuration(self):
        high_price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow,
            access_route=self.route, method=ModelPricing.Method.FIXED_GENERATION,
            rate=Decimal('0.50'), unit=ModelPricing.Unit.GENERATION, currency='USD',
            configuration={'quality': 'high'}, effective_from=self.now-timedelta(days=1))
        standard = self._compare().json()['options']
        high = next(row for row in standard if row['pricing_record_id'] == str(high_price.pk))
        self.assertEqual(high['status'], 'unavailable')
        self.assertIn('does not apply', high['reason'])
        matching = self._compare(quality='high').json()['options']
        high = next(row for row in matching if row['pricing_record_id'] == str(high_price.pk))
        self.assertEqual(high['status'], 'priced')
        self.assertEqual(high['estimated_total'], '1.50')

    def test_formula_needing_provider_usage_does_not_invent_quantities(self):
        formula = {
            'schema_version': 1,
            'components': [
                {'key': 'input', 'quantity_key': 'image_input_tokens', 'unit': 'token', 'rate': '1'},
                {'key': 'output', 'quantity_key': 'image_output_tokens', 'unit': 'token', 'rate': '2'},
            ],
        }
        price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow,
            access_route=self.route, method=ModelPricing.Method.FORMULA, rate=None,
            unit=ModelPricing.Unit.FORMULA, currency='USD', formula_spec=formula,
            effective_from=self.now-timedelta(days=1))
        response = self._compare()
        self.assertEqual(response.status_code, 200)
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(price.pk))
        self.assertEqual(option['status'], 'unavailable')
        self.assertIn('usage', option['reason'])
        self.assertIsNone(option['estimated_total'])

    def test_formula_estimate_multiplies_user_token_estimates_by_output_count(self):
        formula = {
            'schema_version': 1,
            'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token', 'rate': '0.000005'},
                {'key': 'image_output', 'quantity_key': 'image_output_tokens', 'unit': 'token', 'rate': '0.000032'},
            ],
        }
        price = ModelPricing.objects.create(video_model=self.model, workflow=self.workflow,
            access_route=self.route, method=ModelPricing.Method.FORMULA, rate=None,
            unit=ModelPricing.Unit.FORMULA, currency='USD', formula_spec=formula,
            effective_from=self.now-timedelta(days=1))
        response = self._compare(estimated_tokens_per_output={
            'text_input_tokens': 1000, 'image_output_tokens': 2000})
        self.assertEqual(response.status_code, 200, response.content.decode())
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(price.pk))
        self.assertEqual(option['status'], 'priced')
        self.assertEqual(option['estimated_total'], '0.21')
        self.assertEqual(option['formula_quantities'], {
            'text_input_tokens': '3000', 'image_output_tokens': '6000'})
        self.assertEqual(option['formula_quantities_source'], 'user_estimate')

    def test_stock_tool_total_is_calculated_for_outputs_and_variations(self):
        tool = ProductionTool.objects.create(provider=self.provider, offering=self.offering,
            name='Stock library', slug='image-stock-library', kind=ProductionTool.Kind.METERED_SERVICE,
            activities=['stock_assets', 'visual_assets'], production_stages=['image_visual_assets'])
        price = ProductionToolPricing.objects.create(tool=tool, name='Licensed asset',
            cost_type=ProductionToolPricing.CostType.USAGE, method=ProductionToolPricing.Method.PER_UNIT,
            rate=Decimal('0.40'), currency='USD', unit='licensed asset',
            effective_from=self.now-timedelta(days=1))
        response = self._compare(sourcing_method='stock')
        self.assertEqual(response.status_code, 200, response.content.decode())
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(price.pk))
        self.assertEqual(option['estimated_total'], '1.20')
        self.assertEqual(option['pricing_method'], ProductionToolPricing.Method.PER_UNIT)

    def test_free_subscription_tool_remains_selectable_in_asset_comparison(self):
        tool = ProductionTool.objects.create(provider=self.provider, offering=self.offering,
            name='Canva Visual Suite', slug='canva-visual-suite-test', kind=ProductionTool.Kind.SUBSCRIPTION,
            activities=['visual_assets', 'image_generation'], production_stages=['image_visual_assets'])
        price = ProductionToolPricing.objects.create(tool=tool, name='Free plan',
            cost_type=ProductionToolPricing.CostType.SUBSCRIPTION,
            method=ProductionToolPricing.Method.MONTHLY_SUBSCRIPTION, rate=Decimal('0'),
            currency='USD', unit='month', allocation_method=ProductionToolPricing.Allocation.MANUAL,
            effective_from=self.now-timedelta(days=1))
        response = self._compare(sourcing_method='ai_generated')
        self.assertEqual(response.status_code, 200, response.content.decode())
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(price.pk))
        self.assertEqual(option['provider'], self.provider.name)
        self.assertEqual(option['status'], 'priced')
        self.assertEqual(option['estimated_total'], '0.00')
        self.assertEqual(option['pricing']['method'], ProductionToolPricing.Method.MONTHLY_SUBSCRIPTION)

    def test_comparison_rejects_missing_or_unsupported_inputs(self):
        missing = self.client.post(self.url, data='{}', content_type='application/json')
        self.assertEqual(missing.status_code, 400)
        invalid = self._compare(extra_field='ignore')
        self.assertEqual(invalid.status_code, 400)


class StageCatalogueImportTests(TestCase):
    def test_gemini_scriptwriting_prices_use_official_current_and_future_rates(self):
        call_command('populate_researched_catalogue', '--apply', stdout=StringIO())
        model = VideoModel.objects.get(slug='gemini-3-6-flash')
        self.assertEqual(model.provider.slug, 'google')
        self.assertIn('script_creative_development', model.production_stages)
        route = AccessRoute.objects.get(offering__provider=model.provider, name='Gemini API pay-as-you-go')
        current = ModelPricing.objects.get(video_model=model, access_route=route,
            effective_from=datetime(2026, 12, 1, tzinfo=dt_timezone.utc))
        future = ModelPricing.objects.get(video_model=model, access_route=route,
            effective_from=datetime(2027, 1, 1, tzinfo=dt_timezone.utc))
        self.assertEqual(current.formula_spec['components'][0]['rate'], '0.75')
        self.assertEqual(current.formula_spec['components'][1]['rate'], '3.75')
        self.assertEqual(current.effective_until, future.effective_from)
        self.assertEqual(future.formula_spec['components'][0]['rate'], '1.5')
        self.assertEqual(future.formula_spec['components'][1]['rate'], '7.5')
        self.assertIn('ai.google.dev', current.source_url)

    def test_mistral_scriptwriting_option_is_researched_and_selectable(self):
        call_command('populate_researched_catalogue', '--apply', stdout=StringIO())
        model = VideoModel.objects.get(slug='mistral-small-4')
        self.assertEqual(model.provider.slug, 'mistral-ai')
        self.assertIn('script_creative_development', model.production_stages)
        price = ModelPricing.objects.get(video_model=model, method=ModelPricing.Method.FORMULA)
        self.assertEqual(price.verification_status, ModelPricing.Verification.OFFICIAL)
        self.assertEqual(price.formula_spec['components'][0]['rate'], '0.15')
        self.assertIn('mistral.ai', price.source_url)

        catalogue = self.client.get(reverse('pricing:stage-catalogue'), {
            'calculator_type': 'talking_flyer', 'stage_id': 'script_creative_development'}).json()
        option = next(row for row in catalogue['models'] if row['id'] == str(model.pk))
        self.assertEqual(option['pricing_status'], 'verified')
        self.assertEqual(option['pricing'][0]['id'], str(price.pk))

    def test_researched_catalogue_import_is_idempotent(self):
        first = StringIO()
        call_command('populate_researched_catalogue', '--apply', stdout=first)
        tool_count = ProductionTool.objects.count()
        model_count = VideoModel.objects.count()
        second = StringIO()
        call_command('populate_researched_catalogue', '--apply', stdout=second)
        self.assertIn('APPLIED', first.getvalue())
        self.assertIn('created=0', second.getvalue())
        self.assertEqual(ProductionTool.objects.count(), tool_count)
        self.assertEqual(VideoModel.objects.count(), model_count)
