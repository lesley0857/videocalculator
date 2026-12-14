from unittest import TestCase

from apps.pricing.production_workflow import validate_contingency, validate_production_stages


class ProductionWorkflowContractTests(TestCase):
    def test_default_stages_and_linked_catalogue_mode(self):
        rows = validate_production_stages(None, output_currency='NGN',
                                          linked_stage_ids={'video_generation_animation'})
        self.assertEqual(len(rows), 6)
        linked = next(row for row in rows if row['stage_id'] == 'video_generation_animation')
        self.assertEqual(linked['selection_mode'], 'tool')
        self.assertEqual(linked['labour']['currency'], 'NGN')

    def test_catalogue_stage_cannot_be_manual_or_omitted(self):
        with self.assertRaisesRegex(ValueError, 'must use tool selection mode'):
            validate_production_stages(
                [{'stage_id': 'editing_finishing', 'selection_mode': 'manual'}],
                output_currency='USD', linked_stage_ids={'editing_finishing'})
        with self.assertRaisesRegex(ValueError, 'must be included'):
            validate_production_stages([], output_currency='USD', linked_stage_ids={'editing_finishing'})

    def test_contingency_percentage_is_bounded_and_normalized(self):
        self.assertEqual(validate_contingency({'method': 'percentage', 'value': '15'}),
                         {'method': 'percentage', 'value': '15'})
        with self.assertRaisesRegex(ValueError, 'must not exceed 100'):
            validate_contingency({'method': 'percentage', 'value': '101'})

    def test_manual_stage_cost_keeps_provider_and_billing_assumptions(self):
        rows = validate_production_stages([{
            'stage_id': 'editing_finishing', 'selection_mode': 'manual',
            'expenses': [{'id': 'manual_tool', 'name': 'Freelance editor', 'amount': '125', 'provider': 'Studio Co',
                'product': 'Premiere Pro', 'service_description': 'Caption and color finishing', 'access_route': 'Manual service',
                'quantity': '2', 'billing_unit': 'hours', 'pricing_assumption': 'Flat quote from provider', 'notes': 'Includes one revision'}],
        }], output_currency='USD')
        expense = rows[0]['expenses'][0]
        self.assertEqual(expense['provider'], 'Studio Co')
        self.assertEqual(expense['quantity'], '2')
        self.assertEqual(expense['cost_status'], 'user_estimated')
        self.assertEqual(expense['currency'], 'USD')

    def test_manual_stage_cost_rejects_invalid_quantity(self):
        with self.assertRaisesRegex(ValueError, 'quantity'):
            validate_production_stages([{'stage_id': 'editing_finishing', 'selection_mode': 'manual',
                'expenses': [{'name': 'Service', 'amount': '10', 'quantity': '0'}]}], output_currency='USD')
