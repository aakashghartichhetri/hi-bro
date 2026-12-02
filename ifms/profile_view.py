"""Presentation-only selection of school evidence, independent of scoring.

The profile uses one current record per indicator. Historical records and the
unmodified education response are retained for audit and machine-readable use.
Do not silently prefer a prior value when the newest observation is suppressed.
"""
from collections import defaultdict
from math import isfinite
from .ranking import academic_period
from .store import safeurl
from .family import FIT, reviewed_record


def current_records(rows, mode):
    groups = defaultdict(list)
    for row in rows:
        groups[row['metric']].append(row)
    result = []
    for records in groups.values():
        dated = [(academic_period(r['period']), r) for r in records if r['period']]
        if not dated:
            chosen = dict(records[0])
        elif len(dated) == 1:
            p, row = dated[0]
            chosen = dict(row)
            if p:
                chosen['period'] = p
        elif all(p for p, _ in dated):
            period = max(p for p, _ in dated)
            latest = [r for p, r in dated if p == period]
            chosen = dict(latest[0], period=period)
            if len(latest) > 1:
                chosen.update(value=None, status='ambiguous_period', source_url=None,
                              notes='Multiple records refer to the same latest academic year. Review the original records before using a value.')
        else:
            # Nonacademic legacy reporting periods can be shown individually,
            # but are not silently ordered against school-year definitions.
            chosen = dict(records[0], value=None, period=None, status='ambiguous_period', source_url=None,
                          notes='Reporting periods cannot be reliably ordered. Review the underlying source records.')
        v, key = chosen['value'], chosen['metric']
        allowed = ('available', 'demo') if mode == 'demo' else ('available',)
        if chosen['status'] not in allowed:
            chosen['value'] = None
            if chosen['status'] == 'demo' and mode != 'demo':
                chosen.update(status='requires_review', notes='Demonstration records are not live evidence.')
        elif (not isinstance(v, (float, int)) or isinstance(v, bool) or not isfinite(v) or v < 0
              or (chosen['unit'] == '%' and v > 100) or (key == 'class_size' and v <= 0)
              or (key in FIT and v not in (0, 1)) or not safeurl(chosen['source_url'])):
            chosen.update(value=None, status='invalid_record', notes='Value or source requires review.')
        elif mode != 'demo':
            try:
                reviewed_record(key, v, chosen['status'], chosen['source_url'], chosen['notes'] or '')
            except ValueError:
                chosen.update(value=None, status='requires_review', notes='The reviewed measurement contract is incomplete.')
        result.append(chosen)
    return result
