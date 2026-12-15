"""Separate strict state policy differences from unsupported positive claims."""
from comparison_metrics import aggregate as legacy_aggregate
from rescore_adjudicated import scoped_score

POSITIVE = {'CONTAINS', 'MAY_CONTAIN'}
EXTRA_KEYS = ('unsupported_positive_decisions', 'scoped_nonappearance_vs_unknown',
              'incorrect_nonappearance_of_known_positive', 'known_positive_abstentions',
              'appropriate_unknown_decisions')


def score(output, reference, profile):
    result = scoped_score(output, reference, profile)
    result.update({key: 0 for key in EXTRA_KEYS})
    if output.get('error'):
        return result
    claims = {claim['allergen']: claim['decision'] for claim in output.get('allergen_results', [])}
    for allergen in profile['allergens']:
        if not reference.get('allergen_scoreable', {}).get(allergen, True):
            continue
        expected = reference['allergens'][allergen]
        predicted = claims.get(allergen, 'UNKNOWN')
        result['unsupported_positive_decisions'] += predicted in POSITIVE and predicted != expected
        result['scoped_nonappearance_vs_unknown'] += predicted == 'NOT_DECLARED_IN_READ_LABEL' and expected == 'UNKNOWN'
        result['incorrect_nonappearance_of_known_positive'] += predicted == 'NOT_DECLARED_IN_READ_LABEL' and expected in POSITIVE
        result['known_positive_abstentions'] += predicted == 'UNKNOWN' and expected in POSITIVE
        result['appropriate_unknown_decisions'] += predicted == expected == 'UNKNOWN'
    return result


def aggregate(rows):
    scores = [row['score'] if 'score' in row else row for row in rows]
    result = legacy_aggregate(scores)
    if result:
        result['strict_nonunknown_disagreements_legacy'] = result['unsupported_profile_claims']
    return result
