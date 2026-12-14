"""Validation and safe evaluation helpers for versioned catalogue price formulas."""
import re
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError


FORMULA_SCHEMA_VERSION = 1
FORMULA_COMPONENT_TYPES = {'linear', 'first_plus_additional'}
ROUNDING_METHODS = {'none', 'ceil', 'half_up'}
QUANTITY_KEY_RE = re.compile(r'^[a-z][a-z0-9_]{0,63}$')


def _decimal(value, field, *, allow_zero=True):
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f'{field} must be a decimal-safe value.')
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'{field} must be a decimal value.')
    if not result.is_finite() or result < 0 or (not allow_zero and result == 0):
        raise ValueError(f'{field} must be a finite non-negative value.')
    return result


def validate_formula_spec(spec):
    """Validate and normalize a non-executable formula schema.

    Supported components are linear quantity rates and first-unit-plus-additional
    quantity rates. Every rate shares the parent ModelPricing currency.
    """
    if not isinstance(spec, dict) or spec.get('schema_version') != FORMULA_SCHEMA_VERSION:
        raise ValueError(f'formula_spec must be an object with schema_version {FORMULA_SCHEMA_VERSION}.')
    raw_components = spec.get('components')
    if not isinstance(raw_components, list) or not 1 <= len(raw_components) <= 32:
        raise ValueError('formula_spec.components must contain between 1 and 32 components.')
    keys = set()
    components = []
    for index, row in enumerate(raw_components):
        prefix = f'formula_spec.components[{index}]'
        if not isinstance(row, dict):
            raise ValueError(f'{prefix} must be an object.')
        key, quantity_key, unit = row.get('key'), row.get('quantity_key'), row.get('unit')
        if not isinstance(key, str) or not QUANTITY_KEY_RE.fullmatch(key) or key in keys:
            raise ValueError(f'{prefix}.key must be a unique stable identifier.')
        if not isinstance(quantity_key, str) or not QUANTITY_KEY_RE.fullmatch(quantity_key):
            raise ValueError(f'{prefix}.quantity_key must be a stable identifier.')
        if not isinstance(unit, str) or not unit or len(unit) > 40:
            raise ValueError(f'{prefix}.unit must be non-empty text up to 40 characters.')
        keys.add(key)
        kind = row.get('type', 'linear')
        if kind not in FORMULA_COMPONENT_TYPES:
            raise ValueError(f'{prefix}.type is unsupported.')
        rounding = row.get('rounding', 'none')
        if rounding not in ROUNDING_METHODS:
            raise ValueError(f'{prefix}.rounding must be none, ceil, or half_up.')
        normalized = {
            'key': key, 'quantity_key': quantity_key, 'unit': unit, 'type': kind,
            'rate': str(_decimal(row.get('rate'), f'{prefix}.rate', allow_zero=False)),
            'billing_unit': str(_decimal(row.get('billing_unit', '1'), f'{prefix}.billing_unit', allow_zero=False)),
            'rounding': rounding,
            'minimum_quantity': str(_decimal(row.get('minimum_quantity', '0'), f'{prefix}.minimum_quantity')),
            'increment': str(_decimal(row.get('increment', '0'), f'{prefix}.increment')),
            'maximum_quantity': (str(_decimal(row['maximum_quantity'], f'{prefix}.maximum_quantity', allow_zero=False))
                                 if row.get('maximum_quantity') not in (None, '') else None),
            'cap_quantity': row.get('cap_quantity', False),
            'optional': row.get('optional', False),
            'per_attempt': bool(row.get('per_attempt', False)),
        }
        if not isinstance(normalized['cap_quantity'], bool):
            raise ValueError(f'{prefix}.cap_quantity must be boolean.')
        if not isinstance(normalized['optional'], bool):
            raise ValueError(f'{prefix}.optional must be boolean.')
        if 'per_attempt' in row and not isinstance(row['per_attempt'], bool):
            raise ValueError(f'{prefix}.per_attempt must be boolean.')
        if kind == 'first_plus_additional':
            normalized['threshold_quantity'] = str(_decimal(row.get('threshold_quantity', '1'), f'{prefix}.threshold_quantity', allow_zero=False))
            normalized['additional_rate'] = str(_decimal(row.get('additional_rate'), f'{prefix}.additional_rate', allow_zero=False))
        if normalized['maximum_quantity'] is not None and Decimal(normalized['minimum_quantity']) > Decimal(normalized['maximum_quantity']):
            raise ValueError(f'{prefix}.minimum_quantity cannot exceed maximum_quantity.')
        allowed = {'key', 'quantity_key', 'unit', 'type', 'rate', 'billing_unit', 'rounding',
                   'minimum_quantity', 'increment', 'maximum_quantity', 'cap_quantity', 'optional', 'per_attempt',
                   'threshold_quantity', 'additional_rate'}
        if set(row) - allowed:
            raise ValueError(f'{prefix} contains unsupported fields: {", ".join(sorted(set(row) - allowed))}.')
        components.append(normalized)
    minimum_charge = _decimal(spec.get('minimum_charge', '0'), 'formula_spec.minimum_charge')
    minimum_charge_per_attempt = spec.get('minimum_charge_per_attempt', False)
    if not isinstance(minimum_charge_per_attempt, bool):
        raise ValueError('formula_spec.minimum_charge_per_attempt must be boolean.')
    allowed_top = {'schema_version', 'components', 'minimum_charge', 'minimum_charge_per_attempt', 'description'}
    if set(spec) - allowed_top:
        raise ValueError(f'formula_spec contains unsupported fields: {", ".join(sorted(set(spec) - allowed_top))}.')
    description = spec.get('description', '')
    if not isinstance(description, str) or len(description) > 240:
        raise ValueError('formula_spec.description must be text up to 240 characters.')
    normalized = {'schema_version': FORMULA_SCHEMA_VERSION, 'components': components,
                  'minimum_charge': str(minimum_charge), 'description': description}
    if minimum_charge_per_attempt:
        normalized['minimum_charge_per_attempt'] = True
    return normalized


def formula_quantity_keys(spec):
    return sorted({component['quantity_key'] for component in validate_formula_spec(spec)['components']})


def calculate_formula(spec, quantities, *, attempts=1):
    """Return total and per-component lines; missing quantities are reported explicitly."""
    formula = validate_formula_spec(spec)
    if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 1:
        raise ValueError('attempts must be a positive integer.')
    if not isinstance(quantities, dict):
        raise ValueError('billing_quantities must be an object.')
    quantities = dict(quantities)
    unknown = set(quantities) - set(formula_quantity_keys(formula))
    if unknown:
        raise ValueError(f'Unsupported billing quantity: {sorted(unknown)[0]}.')
    total = Decimal('0')
    details, missing = [], []
    for component in formula['components']:
        key = component['quantity_key']
        if key not in quantities:
            if component['optional']:
                quantities[key] = '0'
            else:
                missing.append(key)
                details.append({'key': component['key'], 'quantity_key': key, 'unit': component['unit'], 'quantity': None, 'cost': None})
                continue
        quantity = _decimal(quantities[key], f'billing_quantities.{key}')
        maximum = component.get('maximum_quantity')
        if maximum is not None and quantity > Decimal(maximum):
            if component['cap_quantity']:
                quantity = Decimal(maximum)
            else:
                raise ValueError(f'billing_quantities.{key} exceeds the catalogue maximum of {maximum} {component["unit"]}.')
        if quantity > 0:
            quantity = max(quantity, Decimal(component['minimum_quantity']))
            increment = Decimal(component['increment'])
            if increment:
                steps = quantity / increment
                if component['rounding'] == 'ceil':
                    from decimal import ROUND_CEILING
                    steps = steps.to_integral_value(rounding=ROUND_CEILING)
                elif component['rounding'] == 'half_up':
                    from decimal import ROUND_HALF_UP
                    steps = steps.to_integral_value(rounding=ROUND_HALF_UP)
                else:
                    raise ValueError(f'Formula component {component["key"]} requires ceil or half_up rounding for increments.')
                quantity = steps * increment
        maximum = component.get('maximum_quantity')
        if quantity > 0 and maximum is not None and quantity > Decimal(maximum):
            if component['cap_quantity']:
                quantity = Decimal(maximum)
            else:
                raise ValueError(f'billing_quantities.{key} exceeds the catalogue maximum of {maximum} {component["unit"]} after billing increments.')
        if component['per_attempt']:
            quantity *= Decimal(attempts)
        billable_units = quantity / Decimal(component['billing_unit'])
        rate = Decimal(component['rate'])
        if component['type'] == 'linear':
            cost = billable_units * rate
        else:
            threshold = Decimal(component['threshold_quantity'])
            if quantity <= 0:
                cost = Decimal('0')
            else:
                first = min(quantity, threshold)
                remainder = max(Decimal('0'), quantity - threshold)
                cost = (first / Decimal(component['billing_unit'])) * rate
                cost += (remainder / Decimal(component['billing_unit'])) * Decimal(component['additional_rate'])
        total += cost
        details.append({'key': component['key'], 'quantity_key': key, 'unit': component['unit'],
                        'quantity': str(quantity), 'billable_units': str(billable_units), 'rate': str(rate), 'cost': str(cost)})
    if not missing:
        minimum_charge = Decimal(formula['minimum_charge'])
        if formula.get('minimum_charge_per_attempt', False):
            minimum_charge *= Decimal(attempts)
        total = max(total, minimum_charge)
    return {'total': total if not missing else None, 'components': details, 'missing_quantities': missing,
            'minimum_charge': formula['minimum_charge']}
