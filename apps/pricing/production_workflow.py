"""Shared, calculator-neutral production stage contracts and validation."""
from decimal import Decimal
import re

from apps.pricing.engines.production_cost import decimal_value


STAGES = (
    ('script_creative_development', 'Script & Creative Development'),
    ('image_visual_assets', 'Image & Visual Assets'),
    ('voice_audio_production', 'Voice & Audio Production'),
    ('video_generation_animation', 'Video Generation & Animation'),
    ('editing_finishing', 'Editing & Finishing'),
    ('project_cost_assumptions', 'Project Cost Assumptions'),
)
STAGE_NAMES = dict(STAGES)
STAGE_IDS = frozenset(STAGE_NAMES)
DEFAULT_STAGE_BY_ACTIVITY = {
    'script': 'script_creative_development',
    'concept': 'script_creative_development',
    'prompts': 'script_creative_development',
    'visual_assets': 'image_visual_assets',
    'image_generation': 'image_visual_assets',
    'voice_narration': 'voice_audio_production',
    'tts': 'voice_audio_production',
    'lip_sync': 'voice_audio_production',
    'audio': 'voice_audio_production',
    'video_generation': 'video_generation_animation',
    'editing': 'editing_finishing',
    'finishing': 'editing_finishing',
}
_EXPENSE_ID = re.compile(r'^[A-Za-z0-9_-]{1,80}$')
ZERO = Decimal('0')


def default_stage_for_activities(activities):
    """Map a catalogue activity to the most relevant shared stage."""
    if isinstance(activities, (tuple, list)):
        for activity in activities:
            if activity in DEFAULT_STAGE_BY_ACTIVITY:
                return DEFAULT_STAGE_BY_ACTIVITY[activity]
    return 'video_generation_animation'


def validate_production_stages(raw_stages, *, output_currency, linked_stage_ids=()):
    """Validate and normalize optional production stages.

    An omitted stage list keeps the legacy API contract while emitting the six
    default stages with tool mode only for stages that have linked catalogue
    costs. Direct labour and expenses are always user-entered amounts in the
    selected output currency.
    """
    linked_stage_ids = set(linked_stage_ids)
    if raw_stages is None:
        supplied = [{'stage_id': stage_id,
                     'selection_mode': 'tool' if stage_id in linked_stage_ids else 'skip'}
                    for stage_id, _ in STAGES]
    else:
        if not isinstance(raw_stages, list) or len(raw_stages) > len(STAGES):
            raise ValueError('production_stages must be a list containing no more than six stages.')
        supplied = raw_stages

    normalized = []
    seen_stages = set()
    seen_expenses = set()
    for index, raw in enumerate(supplied):
        if not isinstance(raw, dict):
            raise ValueError(f'production_stages[{index}] must be an object.')
        stage_id = raw.get('stage_id')
        if stage_id not in STAGE_IDS:
            raise ValueError(f'production_stages[{index}].stage_id is not a supported production stage.')
        if stage_id in seen_stages:
            raise ValueError(f'Production stage {stage_id} may only be selected once.')
        seen_stages.add(stage_id)
        mode = raw.get('selection_mode', 'skip')
        if mode not in ('tool', 'manual', 'skip'):
            raise ValueError(f'production_stages[{index}].selection_mode must be tool, manual, or skip.')
        if stage_id in linked_stage_ids and mode != 'tool':
            raise ValueError(f'{STAGE_NAMES[stage_id]} has catalogue costs attached and must use tool selection mode.')
        labour_raw = raw.get('labour') or {}
        if not isinstance(labour_raw, dict):
            raise ValueError(f'production_stages[{index}].labour must be an object.')
        labour_method = labour_raw.get('method', 'none')
        labour = {'method': labour_method, 'hours': '0', 'rate': '0', 'amount': '0',
                  'currency': output_currency}
        if labour_method == 'hours_rate':
            hours = decimal_value(labour_raw.get('hours'), f'production_stages[{index}].labour.hours', minimum=ZERO)
            rate = decimal_value(labour_raw.get('rate'), f'production_stages[{index}].labour.rate', minimum=ZERO)
            labour.update({'hours': str(hours), 'rate': str(rate), 'amount': str(hours * rate)})
        elif labour_method == 'fixed':
            amount = decimal_value(labour_raw.get('amount'), f'production_stages[{index}].labour.amount', minimum=ZERO)
            labour['amount'] = str(amount)
        elif labour_method != 'none':
            raise ValueError(f'production_stages[{index}].labour.method must be none, hours_rate, or fixed.')
        if mode == 'skip' and Decimal(labour['amount']) > ZERO:
            raise ValueError(f'Skipped stage {stage_id} cannot include labour; select manual mode or remove the labour amount.')
        expenses_raw = raw.get('expenses', [])
        if not isinstance(expenses_raw, list) or len(expenses_raw) > 50:
            raise ValueError(f'production_stages[{index}].expenses must be a list containing no more than 50 expenses.')
        expenses = []
        for expense_index, expense in enumerate(expenses_raw):
            if not isinstance(expense, dict):
                raise ValueError(f'production_stages[{index}].expenses[{expense_index}] must be an object.')
            expense_id = expense.get('id')
            if expense_id is not None:
                if not isinstance(expense_id, str) or not _EXPENSE_ID.fullmatch(expense_id):
                    raise ValueError(f'production_stages[{index}].expenses[{expense_index}].id is invalid.')
                if expense_id in seen_expenses:
                    raise ValueError('A stage expense may only be included once.')
                seen_expenses.add(expense_id)
            name = expense.get('name')
            if not isinstance(name, str) or not name.strip() or len(name) > 160:
                raise ValueError(f'production_stages[{index}].expenses[{expense_index}].name must contain 1–160 characters.')
            amount = decimal_value(expense.get('amount'), f'production_stages[{index}].expenses[{expense_index}].amount', minimum=ZERO)
            optional_text = {}
            for key, limit in (('provider', 160), ('product', 160), ('service_description', 500),
                               ('access_route', 160), ('billing_unit', 40), ('pricing_assumption', 500), ('notes', 1000)):
                value = expense.get(key, '')
                if not isinstance(value, str) or len(value) > limit:
                    raise ValueError(f'production_stages[{index}].expenses[{expense_index}].{key} must be text of at most {limit} characters.')
                optional_text[key] = value.strip()
            quantity = decimal_value(expense.get('quantity', '1'),
                f'production_stages[{index}].expenses[{expense_index}].quantity', minimum=Decimal('0.000001'))
            expenses.append({'id': expense_id, 'name': name.strip(), 'amount': str(amount),
                             'currency': output_currency, 'quantity': str(quantity),
                             'cost_status': 'user_estimated', 'source': 'user_provided', **optional_text})
        normalized.append({'stage_id': stage_id, 'stage_name': STAGE_NAMES[stage_id],
                           'selection_mode': mode, 'labour': labour, 'expenses': expenses})

    missing = linked_stage_ids - seen_stages
    if missing:
        raise ValueError('Production stages with catalogue costs must be included: ' + ', '.join(sorted(missing)) + '.')
    return normalized


def validate_contingency(value):
    """Normalize a non-recursive contingency allowance; omitted means zero."""
    if value in (None, ''):
        return {'method': 'none', 'value': '0'}
    if not isinstance(value, dict):
        raise ValueError('contingency must be an object.')
    method = value.get('method', 'none')
    if method == 'none':
        amount = Decimal('0')
    elif method == 'percentage':
        amount = decimal_value(value.get('value'), 'contingency percentage', minimum=ZERO)
        if amount > Decimal('100'):
            raise ValueError('contingency percentage must not exceed 100.')
    elif method == 'fixed':
        amount = decimal_value(value.get('value'), 'fixed contingency amount', minimum=ZERO)
    else:
        raise ValueError('contingency method must be none, percentage, or fixed.')
    return {'method': method, 'value': str(amount)}
