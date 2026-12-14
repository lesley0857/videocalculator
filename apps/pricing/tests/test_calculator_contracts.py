from unittest import TestCase

from apps.pricing.contracts import validate_talking_flyer_contract, validate_video_generation_contract


class CalculatorContractTests(TestCase):
    def test_talking_flyer_preserves_exact_clip_timing(self):
        contract = validate_talking_flyer_contract({
            'schema_version': 1, 'script': 'Hello there', 'word_count': 2, 'narration_wpm': 120,
            'narration_duration_seconds': '1', 'clip_plan': {'schema_version': 1, 'clips': [
                {'sequence': 1, 'word_count': 1, 'text': 'Hello', 'duration_seconds': '4',
                 'reserved_duration_seconds': '1', 'usable_duration_seconds': '3'},
                {'sequence': 2, 'word_count': 1, 'text': 'there', 'duration_seconds': '6',
                 'reserved_duration_seconds': '2', 'usable_duration_seconds': '4'},
            ]},
        })
        self.assertEqual(contract['clip_plan']['total_planned_generated_duration_seconds'], '10')
        self.assertEqual(contract['clip_plan']['total_usable_duration_seconds'], '7')
        self.assertEqual([clip['duration_seconds'] for clip in contract['clip_plan']['clips']], ['4', '6'])

    def test_talking_flyer_retains_customer_workflow_selections(self):
        value = {'schema_version': 1, 'script': 'Hello there', 'word_count': 2, 'narration_wpm': 120,
            'script_preparation_method': 'ai_assisted', 'project_title': 'Launch flyer',
            'audio_approach': 'existing', 'preferred_clip_duration_seconds': '10',
            'reserved_seconds_per_clip': '1', 'narration_duration_seconds': '1',
            'clip_plan': {'schema_version': 1, 'clips': [
                {'sequence': 1, 'word_count': 2, 'text': 'Hello there', 'duration_seconds': '4',
                 'reserved_duration_seconds': '1', 'usable_duration_seconds': '3'}]}}
        contract = validate_talking_flyer_contract(value)
        self.assertEqual(contract['project_title'], 'Launch flyer')
        self.assertEqual(contract['script_preparation_method'], 'ai_assisted')
        self.assertEqual(contract['reserved_seconds_per_clip'], '1')

    def test_talking_flyer_preserves_script_costing_context_and_usage_assumptions(self):
        value = {'schema_version': 1, 'script': 'A concise launch script', 'word_count': 4,
            'narration_wpm': 120, 'narration_duration_seconds': '2', 'script_title': 'Launch',
            'script_preparation_method': 'ai_assisted', 'project_idea': 'Introduce the new product',
            'original_prompt': 'Write a friendly product launch', 'additional_context': 'Audience is local families',
            'future_refinement_description': 'Make the call to action clearer', 'revision_rounds': 2,
            'future_refinement_rounds': 1,
            'script_usage_assumptions': {'historical_initial': {'input_tokens': '90'},
                'historical_revisions': {'input_tokens': '100', 'output_tokens': '40'},
                'future_refinement': {'input_tokens': '110'}},
            'clip_plan': {'schema_version': 1, 'clips': [{'sequence': 1, 'word_count': 4,
                'text': 'A concise launch script', 'duration_seconds': '4',
                'reserved_duration_seconds': '0', 'usable_duration_seconds': '4'}]}}
        contract = validate_talking_flyer_contract(value)
        self.assertEqual(contract['original_prompt'], value['original_prompt'])
        self.assertEqual(contract['script'], value['script'])
        self.assertEqual(contract['word_count'], 4)
        self.assertEqual(contract['revision_rounds'], 2)
        self.assertEqual(contract['script_usage_assumptions']['future_refinement']['input_tokens'], '110')

    def test_talking_flyer_rejects_gaps_and_inconsistent_usable_duration(self):
        value = {'schema_version': 1, 'word_count': 1, 'narration_wpm': 120,
            'narration_duration_seconds': '1', 'clip_plan': {'schema_version': 1, 'clips': [
                {'sequence': 2, 'word_count': 1, 'duration_seconds': '4', 'reserved_duration_seconds': '1', 'usable_duration_seconds': '2'}]}}
        with self.assertRaisesRegex(ValueError, 'usable duration'):
            validate_talking_flyer_contract(value)

    def test_video_generation_script_preparation_contract(self):
        value = {'schema_version': 1, 'video_brief': 'A short product explainer',
            'target_finished_duration_seconds': '20',
            'script_preparation_method': 'ai_assisted', 'script': 'Opening scene',
            'scriptwriting_tool_id': 'tool-1', 'scenes': [{'sequence': 1, 'description': 'Product reveal', 'planned_duration_seconds': 6}]}
        result = validate_video_generation_contract(value, [{'tool_id': 'tool-1'}])
        self.assertEqual(result['scenes'][0]['planned_duration_seconds'], '6')
        with self.assertRaisesRegex(ValueError, 'priced scriptwriting tool'):
            validate_video_generation_contract(value, [])
