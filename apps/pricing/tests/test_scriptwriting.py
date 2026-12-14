import json
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.pricing.models import ModelPricing, SubscriptionPlan
from apps.video_registry.models import AccessRoute, Provider, ProviderOffering, Specialty, VideoModel, Workflow


@override_settings(TALKING_FLYER_ESTIMATED_TOKENS_PER_WORD='1')
class ScriptWritingComparisonTests(TestCase):
    def setUp(self):
        self.provider = Provider.objects.create(name='Script Provider', slug='script-provider')
        self.specialty, _ = Specialty.objects.get_or_create(
            name='Scriptwriting and creative development',
            defaults={'slug': 'scriptwriting-creative-development'})
        self.provider.specialties.add(self.specialty)
        self.offering = ProviderOffering.objects.create(provider=self.provider, name='Script API',
            slug='script-api', offering_type=ProviderOffering.OfferingType.API)
        self.offering.specialties.add(self.specialty)
        self.model = VideoModel.objects.create(provider=self.provider, name='Script Model',
            slug='script-model', version='v1', production_stages=['script_creative_development'])
        self.model.offerings.add(self.offering)
        self.workflow, _ = Workflow.objects.get_or_create(name='Text generation', slug='text-generation')
        self.model.workflows.add(self.workflow)
        self.route = AccessRoute.objects.create(offering=self.offering, name='Direct API',
            route_type=AccessRoute.RouteType.API, pricing_method=AccessRoute.PricingMethod.PER_USE)
        self.route.video_models.add(self.model)
        now = timezone.now()
        self.price = ModelPricing.objects.create(
            video_model=self.model, workflow=self.workflow, access_route=self.route,
            method=ModelPricing.Method.FORMULA, unit=ModelPricing.Unit.FORMULA, currency='USD',
            formula_spec={'schema_version': 1, 'components': [
                {'key': 'input', 'quantity_key': 'input_tokens', 'unit': 'token',
                 'rate': '1', 'billing_unit': '1'},
                {'key': 'output', 'quantity_key': 'output_tokens', 'unit': 'token',
                 'rate': '1', 'billing_unit': '1'},
                {'key': 'cached_input', 'quantity_key': 'cached_input_tokens', 'unit': 'token',
                 'rate': '1', 'billing_unit': '1', 'optional': True},
                {'key': 'cache_write', 'quantity_key': 'cache_write_5m_tokens', 'unit': 'token',
                 'rate': '1', 'billing_unit': '1', 'optional': True},
            ]},
            effective_from=now-timedelta(days=1),
            verification_status=ModelPricing.Verification.OFFICIAL,
            source_url='https://provider.example/pricing', checked_at=now,
        )

    def test_comparison_calculates_input_output_context_and_revision_usage(self):
        response = self.client.post(reverse('pricing:scriptwriting-comparison'), data=json.dumps({
            'script': 'one two three four',
            'requested_changes': 'make call clearer',
            'production_requirements': {'scenes': [{'description': 'local families'}]},
            'revision_rounds': 2,
        }), content_type='application/json')

        self.assertEqual(response.status_code, 200)
        option = next(row for row in response.json()['options'] if row['pricing_record_id'] == str(self.price.pk))
        self.assertEqual(option['estimate']['assumptions']['input_tokens'], 6)
        self.assertEqual(option['estimate']['assumptions']['output_tokens'], 4)
        self.assertEqual(option['estimate']['assumptions']['revision_input_tokens'], 9)
        self.assertEqual(option['estimate']['initial_cost'], '10.00')
        self.assertEqual(option['estimate']['revision_cost'], '26.00')
        self.assertEqual(option['estimate']['total_cost'], '36.00')
        self.assertEqual(option['pricing']['source_url'], 'https://provider.example/pricing')

    def test_comparison_rejects_non_requirement_fields(self):
        response = self.client.post(reverse('pricing:scriptwriting-comparison'), data=json.dumps({
            'script': 'A script', 'production_requirements': {'confirmed': True},
        }), content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_comparison_includes_published_plan_evidence_and_package_notes(self):
        now = timezone.now()
        plan = SubscriptionPlan.objects.create(
            provider=self.provider, provider_offering=self.offering, name='Monthly',
            slug='monthly', period=SubscriptionPlan.Period.MONTHLY,
            subscription_price=Decimal('12.50'), currency='USD',
            effective_from=now-timedelta(days=1), is_active=True,
            verification_status=SubscriptionPlan.Verification.OFFICIAL,
            source_url='https://provider.example/plans', checked_at=now,
            notes='Usage varies by account.',
        )
        self.offering.notes = 'Consumer app access is separate from API.'
        self.offering.reference_url = 'https://provider.example/official'
        self.offering.save(update_fields=['notes', 'reference_url'])

        response = self.client.post(reverse('pricing:scriptwriting-comparison'), data=json.dumps({
            'script': 'A script',
        }), content_type='application/json')

        self.assertEqual(response.status_code, 200)
        result = response.json()
        plan_row = next(row for row in result['subscription_plans'] if row['name'] == plan.name)
        self.assertEqual(plan_row['price'], '12.50000000')
        self.assertEqual(plan_row['source_url'], 'https://provider.example/plans')
        package = next(row for row in result['provider_packages'] if row['provider'] == self.provider.name)
        offering = next(row for row in package['offerings'] if row['name'] == self.offering.name)
        self.assertEqual(offering['notes'], 'Consumer app access is separate from API.')
        self.assertEqual(offering['reference_url'], 'https://provider.example/official')
