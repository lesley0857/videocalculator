from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.pricing.formulae import calculate_formula, validate_formula_spec
from apps.pricing.models import ModelPricing
from apps.video_registry.models import Provider, VideoModel, Workflow


class PricingFormulaTests(TestCase):
    def setUp(self):
        self.image_formula = {
            'schema_version': 1,
            'components': [
                {'key': 'text_input', 'quantity_key': 'text_input_tokens', 'unit': 'token',
                 'rate': '5', 'billing_unit': '1000000'},
                {'key': 'image_output', 'quantity_key': 'image_output_tokens', 'unit': 'token',
                 'rate': '40', 'billing_unit': '1000000'},
                {'key': 'references', 'quantity_key': 'reference_images', 'unit': 'image', 'rate': '0.01'},
            ],
            'minimum_charge': '0.05',
        }

    def test_combined_token_and_per_image_formula_uses_decimal_rates(self):
        result = calculate_formula(self.image_formula, {
            'text_input_tokens': '200000', 'image_output_tokens': '100000', 'reference_images': '2',
        })
        self.assertEqual(result['total'], Decimal('5.02'))
        self.assertEqual(len(result['components']), 3)

    def test_first_megapixel_and_additional_megapixel_rate(self):
        formula = {'schema_version': 1, 'components': [{
            'key': 'output_image', 'quantity_key': 'megapixels', 'unit': 'megapixel',
            'type': 'first_plus_additional', 'rate': '0.06', 'additional_rate': '0.02',
        }]}
        result = calculate_formula(formula, {'megapixels': '3.5'})
        self.assertEqual(result['total'], Decimal('0.11'))

    def test_rounding_increments_minimum_quantity_and_charge(self):
        formula = {'schema_version': 1, 'components': [{
            'key': 'audio', 'quantity_key': 'audio_seconds', 'unit': 'second',
            'rate': '0.01', 'increment': '60', 'rounding': 'ceil', 'minimum_quantity': '90',
        }], 'minimum_charge': '1.00'}
        result = calculate_formula(formula, {'audio_seconds': '61'})
        self.assertEqual(result['components'][0]['quantity'], '120')
        self.assertEqual(result['total'], Decimal('1.20'))

    def test_missing_required_quantity_is_incomplete_not_zero(self):
        result = calculate_formula(self.image_formula, {'text_input_tokens': '100'})
        self.assertIsNone(result['total'])
        self.assertEqual(result['missing_quantities'], ['image_output_tokens', 'reference_images'])

    def test_maximum_quantity_rejects_excess_and_per_attempt_multiplies(self):
        formula = {'schema_version': 1, 'components': [{
            'key': 'input_video', 'quantity_key': 'input_video_seconds', 'unit': 'second',
            'rate': '0.02', 'maximum_quantity': '30', 'per_attempt': True,
        }]}
        self.assertEqual(calculate_formula(formula, {'input_video_seconds': '5'}, attempts=2)['total'], Decimal('0.20'))
        with self.assertRaises(ValueError):
            calculate_formula(formula, {'input_video_seconds': '31'}, attempts=2)

    def test_zero_optional_quantity_does_not_trigger_component_minimum_quantity(self):
        formula = {'schema_version': 1, 'components': [{
            'key': 'reference_video', 'quantity_key': 'reference_video_seconds', 'unit': 'second',
            'rate': '0.02', 'minimum_quantity': '5', 'optional': True,
        }]}
        self.assertEqual(calculate_formula(formula, {})['total'], Decimal('0'))
        self.assertEqual(calculate_formula(formula, {'reference_video_seconds': '0'})['total'], Decimal('0'))
        self.assertEqual(calculate_formula(formula, {'reference_video_seconds': '0.1'})['total'], Decimal('0.10'))

    def test_increment_rounding_cannot_exceed_a_hard_quantity_maximum(self):
        formula = {'schema_version': 1, 'components': [{
            'key': 'audio', 'quantity_key': 'audio_seconds', 'unit': 'second', 'rate': '1',
            'increment': '6', 'rounding': 'ceil', 'maximum_quantity': '10',
        }]}
        with self.assertRaisesRegex(ValueError, 'after billing increments'):
            calculate_formula(formula, {'audio_seconds': '9'})

    def test_minimum_charge_and_minimum_charge_per_attempt(self):
        formula = {'schema_version': 1, 'minimum_charge': '80', 'minimum_charge_per_attempt': True,
            'components': [{'key': 'output', 'quantity_key': 'seconds', 'unit': 'second', 'rate': '30', 'per_attempt': True}]}
        self.assertEqual(calculate_formula(formula, {'seconds': '1'}, attempts=1)['total'], Decimal('80'))
        self.assertEqual(calculate_formula(formula, {'seconds': '1'}, attempts=2)['total'], Decimal('160'))

    def test_zero_negative_decimal_invalid_and_large_quantities(self):
        formula = {'schema_version': 1, 'components': [{'key': 'characters', 'quantity_key': 'characters',
            'unit': 'character', 'rate': '0.00008', 'billing_unit': '1'}]}
        self.assertEqual(calculate_formula(formula, {'characters': '0'})['total'], Decimal('0'))
        self.assertEqual(calculate_formula(formula, {'characters': '0.5'})['total'], Decimal('0.000040'))
        self.assertEqual(calculate_formula(formula, {'characters': '1000000000000'})['total'], Decimal('80000000.00000'))
        for value in ('-1', 'not-a-number', 'NaN', 'Infinity'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                calculate_formula(formula, {'characters': value})

    def test_supported_usage_units_cover_tokens_images_audio_video_and_credits(self):
        cases = [
            ('tokens', 'token', '1000000', '5', '200000', '1'),
            ('images', 'image', '1', '0.05', '2', '0.10'),
            ('megapixels', 'megapixel', '1', '0.02', '3.5', '0.070'),
            ('audio_seconds', 'second', '1', '0.01', '30', '0.30'),
            ('video_seconds', 'second', '1', '30', '5', '150'),
            ('credits', 'credit', '1', '0.01', '150', '1.50'),
        ]
        for key, unit, billing_unit, rate, quantity, expected in cases:
            with self.subTest(unit=unit, key=key):
                formula = {'schema_version': 1, 'components': [{'key': 'usage', 'quantity_key': key,
                    'unit': unit, 'billing_unit': billing_unit, 'rate': rate}]}
                self.assertEqual(calculate_formula(formula, {key: quantity})['total'], Decimal(expected))

    def test_formula_attempt_count_must_be_positive_integer(self):
        formula = {'schema_version': 1, 'components': [{'key': 'usage', 'quantity_key': 'count', 'unit': 'unit', 'rate': '1'}]}
        for attempts in (0, -1, True, 1.5):
            with self.subTest(attempts=attempts), self.assertRaises(ValueError):
                calculate_formula(formula, {'count': '1'}, attempts=attempts)

    def test_formula_rejects_arbitrary_expressions_and_unknown_fields(self):
        invalid = {'schema_version': 1, 'components': [{'key': 'x', 'quantity_key': 'tokens', 'unit': 'token',
            'rate': '0.1', 'expression': '__import__("os").system("whoami")'}]}
        with self.assertRaises(ValueError):
            validate_formula_spec(invalid)

    def test_model_price_stores_only_validated_formula_rate_and_is_immutable(self):
        provider = Provider.objects.create(name='Formula Provider', slug='formula-provider')
        model = VideoModel.objects.create(provider=provider, name='Formula Model', slug='formula-model', version='v1')
        workflow = Workflow.objects.get(slug='text-to-video')
        row = ModelPricing.objects.create(video_model=model, workflow=workflow,
            method=ModelPricing.Method.FORMULA, rate=None, unit=ModelPricing.Unit.FORMULA, currency='USD',
            formula_spec=self.image_formula, verification_status='officially_documented',
            source_url='https://prices.example.test', checked_at=timezone.now())
        row.formula_spec['components'][0]['rate'] = '999'
        with self.assertRaises(ValidationError):
            row.save()

