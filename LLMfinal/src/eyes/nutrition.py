"""Compare verified sugar with a mass-based profile without changing the label."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_MASS = re.compile(r'(?<![\d.,-])(\d+(?:\.\d+)?)\s*(kg|킬로그램|그램|g)(?![A-Za-z])', re.I)
_VOLUME = re.compile(r'\d\s*(?:ml|mL|밀리리터|리터|ℓ|l)(?![A-Za-z])', re.I)


def _mass(text):
    text = unicodedata.normalize('NFKC', str(text or ''))
    if (re.search(r'[~～×*+−–—﹣－-]|(?:\d|[gG]|\))\s*[xX]\s*\d', text)
            or _VOLUME.search(text)):
        return None
    values = {Decimal(m[1]) * (1000 if m[2].lower() in {'kg', '킬로그램'} else 1)
              for m in _MASS.finditer(text)}
    return next(iter(values)) if len(values) == 1 else None


def compare_sugar(sugar, limit_g_per_100g, net_quantity=None):
    """Use an explicit gram basis, or the verified mass for a total-pack basis.

    A volume label never implies a mass. A serving with no gram amount never
    borrows the whole package's mass. Unknown/ambiguous values stay unknown.
    """
    if limit_g_per_100g is None:
        return None
    result = {'decision': 'UNKNOWN', 'limit_g_per_100g': limit_g_per_100g,
              'value_g_per_100g': None, 'basis_amount_g': None,
              'reason': 'sugar_unavailable'}
    if not sugar:
        return result
    basis = unicodedata.normalize('NFKC', str(sugar.get('basis') or ''))
    result.update(source_value_g=sugar.get('value_g'), source_basis=basis)
    try:
        value = Decimal(str(sugar.get('value_g')))
        limit = Decimal(str(limit_g_per_100g))
        if not value.is_finite() or not limit.is_finite() or value < 0 or not 0 <= limit <= 100:
            raise InvalidOperation
    except (InvalidOperation, ValueError, TypeError):
        result['reason'] = 'invalid_numeric_value'
        return result
    amount = _mass(basis)
    method = 'explicit_mass_basis'
    if amount is None and not _VOLUME.search(basis) and re.fullmatch(r'\s*총\s*(?:내용량|중량)\s*(?:당|기준)?\s*', basis):
        amount = _mass(net_quantity)
        method = 'verified_total_mass'
    if amount is None or amount <= 0:
        result['reason'] = 'volume_basis' if _VOLUME.search(basis) or (method == 'verified_total_mass' and _VOLUME.search(str(net_quantity or ''))) else 'mass_basis_unconfirmed'
        return result
    if value > amount:
        result['reason'] = 'inconsistent_sugar_and_mass'
        return result
    normalized = value * Decimal(100) / amount
    result.update(decision='WITHIN_LIMIT' if normalized <= limit else 'EXCEEDS_LIMIT',
                  value_g_per_100g=float(normalized), basis_amount_g=float(amount),
                  normalization_method=method, reason=None)
    return result


def comparison_sentence(comparison):
    if not comparison:
        return None
    if comparison['decision'] == 'UNKNOWN':
        if comparison.get('reason') == 'volume_basis':
            return '부피 표시라 100그램 중량 기준과 비교하지 않았어요.'
        return '100그램 기준으로 비교할 중량을 확인하지 못했어요.'
    amount = comparison['value_g_per_100g']
    prefix = '' if comparison['basis_amount_g'] == 100 else f'100그램당 {amount:.6g}그램으로 환산해 '
    relation = '이하예요.' if comparison['decision'] == 'WITHIN_LIMIT' else '초과예요.'
    return prefix + f"설정한 {comparison['limit_g_per_100g']:g}그램 기준 " + relation
