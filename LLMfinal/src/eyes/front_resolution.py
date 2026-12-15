"""Explain a lookup failure without equating unreadable text with absence."""
import re
from .front_lookup import norm,sizes,identity_index,informative


def annotate(observation,match,products):
    result=dict(match);status=match['status']
    direct={'matched':'matched','conflict':'identity_conflict','stale':'catalog_stale',
            'unavailable':'catalog_unavailable','ambiguous':'identity_ambiguous'}
    if status in direct:
        result['resolution']=direct[status];return result
    if match.get('front_candidates'):
        result['resolution']='candidates';return result
    high=norm(observation.get('text',''));amounts=sizes(observation.get('text',''))
    soft_amounts=sizes(' '.join(x['text'] for x in observation.get('front_lines',[]) if x.get('confidence',0)>=.7))
    if high and len(amounts)==1 and (not soft_amounts or amounts==soft_amounts) and not observation.get('foreign_market'):
        # The identity-only index has no authority to supply food facts. It can
        # establish a literal name/size query for which the active food DB has no row.
        known=[g for g in identity_index() if informative(g['name']) and norm(g['name']) in high]
        known=[g for g in known if not any(norm(g['name'])!=norm(h['name']) and norm(g['name']) in norm(h['name']) for h in known)]
        exact=[g for g in known if sizes(g.get('quantity') or '')==amounts]
        identities={(norm(g['name']),tuple(sorted(amounts))) for g in exact}
        active={p.id for p in products}
        active_literal=any(norm(p.name) in {norm(g['name']) for g in exact} and sizes(p.quantity)==amounts for p in products)
        eligible=any(active.intersection(g.get('eligible_ids',[])) for g in exact)
        if len(identities)==1 and not active_literal and not eligible:
            row=exact[0];result.update(resolution='catalog_not_found',recognized_identity={'name':row['name'],'quantity':row['quantity'],'basis':'literal_high_confidence_ocr_and_identity_index'})
            return result
    readable=any(re.search(r'[가-힣A-Za-z]{2,}',x.get('text','')) for x in observation.get('lines',[]))
    result['resolution']='identity_incomplete' if readable or amounts else 'recognition_failed'
    return result
