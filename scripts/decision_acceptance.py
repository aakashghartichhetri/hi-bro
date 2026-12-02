"""Independent HTTP verification of the V7 decision surfaces (no data writes)."""
if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')
import argparse,csv,hashlib,io,json
from pathlib import Path
import httpx

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--require-live',action='store_true');p.add_argument('--output',type=Path);a=p.parse_args()
    with httpx.Client(base_url=a.base.rstrip('/'),timeout=30,trust_env=False) as h:
        def get(path,**params):r=h.get('/api/v1'+path,params=params);r.raise_for_status();return r.json()
        m=get('/overview')['release'];rid=m['release_id'];mode='live' if a.require_live else 'demo';assert m['mode']==mode
        z='11374' if a.require_live else '10002';catalog=get('/schools',zip=z,grade='5',sort='name',limit=100);assert catalog['release']['release_id']==rid
        assert len(catalog['items'])>=2,'Need at least two actual schools in acceptance ZIP'
        ids=[s['id'] for s in catalog['items'][:4]];selection=','.join(ids);weights='55,20,10,10,5';result=get('/decision',ids=selection,priorities=weights);assert result['release_id']==rid and result['mode']==mode
        assert {s['id'] for s in result['items']}==set(ids) and {x['school_id'] for x in result['tradeoffs']}==set(ids)
        checks=[]
        def mark(name):checks.append({'name':name,'passed':True})
        for p in result['passports']:
            assert p['mode']==mode and p['release_id']==rid and len(p['indicators'])==p['indicator_count']==10
            assert p['available_count']==sum(x['value'] is not None for x in p['indicators']) and p['coverage_pct']==100*p['available_count']/10
            data=dict(p);digest=data.pop('evidence_sha256');assert hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()==digest
            params={'period':p['education_period']} if p['education_period'] else {};q=get('/schools/'+p['school']['id']+'/passport',**params);assert q==p
            hist=get('/schools/'+p['school']['id']+'/history');assert hist['release_id']==rid and hist['mode']==mode and hist['school_id']==p['school']['id'];assert hist['periods']==sorted(set(hist['periods']))
            assert all([x['period'] for x in s['points']]==hist['periods'] for s in hist['series'])
        mark('passport coverage and reproducible payload hashes; school history periods')
        scored=[s for s in result['items'] if s['ranking']['score'] is not None]
        for s in scored:
            own=[x for x in s['ranking']['components'] if x['weight']>0];dom=[]
            for t in scored:
                if t['id']==s['id']:continue
                other={x['key']:x['value'] for x in t['ranking']['components']}
                better=[other[x['key']]>=x['value'] if x['higher_is_preferred'] else other[x['key']]<=x['value'] for x in own]
                if all(better) and any(other[x['key']]!=x['value'] for x in own):dom.append(t['id'])
            tr=next(x for x in result['tradeoffs'] if x['school_id']==s['id']);assert tr['comparable'] and tr['non_dominated']==(not dom) and set(tr['dominated_by'])==set(dom)
        assert all(not t['comparable'] and t['non_dominated'] is None for t in result['tradeoffs'] if t['school_id'] not in {x['id'] for x in scored})
        mark('independent raw-value Pareto comparison')
        raw=h.get('/api/v1/decision.csv',params={'ids':selection,'priorities':weights});raw.raise_for_status();assert 'ifms-family-evidence.csv' in raw.headers['content-disposition']
        rows=list(csv.DictReader(io.StringIO(raw.text)));assert len({(r['school_id'],r['indicator']) for r in rows})==len(rows)
        for s in result['items']:
            subset={r['indicator']:r for r in rows if r['school_id']==s['id']};assert len(subset)>=10
            assert all(x['release_id']==rid and x['mode']==mode for x in subset.values())
            for x in s['ranking']['components']:
                row=subset[x['key']];assert int(row['applied_weight'])==x['weight'];assert (float(row['value']) if row['value'] else None)==x['value']
        mark('family report CSV reflects actual applied indicators and weights')
        history=get('/history');assert history['release_id']==rid and history['mode']==mode
        for pair in history['pairs']:
            assert int(pair['to'][:4])-int(pair['from'][:4])==1
            assert 0<=pair['matched']<=pair['eligible_current_catalog'];assert pair['areas'][0]['matched']==pair['matched']
            assert all(x['higher']+x['lower']+x['unchanged']==x['matched'] for x in pair['areas'])
        if history['panel']['available']:assert history['panel']['schools']>=30 and history['panel']['observations']==history['panel']['schools']*3 and history['panel']['ci_low']<=history['panel']['estimate']<=history['panel']['ci_high']
        for metric in ('attendance_rate','traffic'):
            layer=get('/map/evidence',metric=metric);assert layer['release']['release_id']==rid and layer['mapped_count']==len(layer['items'])
            vals=[s['value'] for s in layer['items'] if s['value'] is not None];assert layer['available_count']==len(vals)
            assert layer['scale_min']==(min(vals) if vals else None) and layer['scale_max']==(max(vals) if vals else None)
        mark('map evidence counts and citywide numeric scale')
        assert get('/overview')['release']['release_id']==rid;mark('longitudinal and panel consistency; unchanged release')
        report={'passed':True,'mode':mode,'release_id':rid,'zip':z,'schools':ids,'comparison_mode':result['ranking']['mode'],'scored':len(scored),'historical_pairs':len(history['pairs']),'panel_available':history['panel']['available'],'checks':checks,'limitation':'Internal consistency and independent recalculation; does not independently authenticate every optional reviewed source or imply live data completeness.'}
        print(json.dumps(report,indent=2))
        if a.output:a.output.write_text(json.dumps(report,indent=2)+'\n')
    return 0
if __name__=='__main__':raise SystemExit(main())
