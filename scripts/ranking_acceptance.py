"""Read-only ranking check against an existing running release (no downloads)."""

if not __debug__:
    raise SystemExit('Acceptance checks require Python assertions; unset PYTHONOPTIMIZE and do not use python -O.')

import argparse,json,math
from pathlib import Path
import httpx
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',default='http://127.0.0.1:8000');p.add_argument('--zip',dest='zip_code');p.add_argument('--grade',default='');p.add_argument('--require-live',action='store_true');p.add_argument('--min-results',type=int,default=0);p.add_argument('--output',type=Path);a=p.parse_args()
with httpx.Client(base_url=a.base.rstrip('/'),timeout=30,trust_env=False) as c:
    def get(path,**params):
        r=c.get('/api/v1'+path,params=params);r.raise_for_status();return r.json()
    ready=get('/ready');assert ready['mode']==('live' if a.require_live else 'demo'),'Mode mismatch'
    filters={'zip':a.zip_code or '', 'grade':a.grade}; reports=[]; selected=None; initial_release=None
    for mode in ('name','auto','traffic','balanced','learning','climate','class_size','core','whole_child','attendance','teacher_climate','family_match','family_full','family_essential','school_core','school_evidence','wellbeing','family_trust','instruction','growth'):
        result=get('/schools',sort=mode,limit=100,page=1,**filters); rows=result['items']; m=result['ranking'];release=result['release']['release_id']
        if initial_release is None:initial_release=release
        assert release==initial_release,'Release changed between ranking modes'
        for i in range(2,math.ceil(result['total']/100)+1):
            page=get('/schools',sort=mode,limit=100,page=i,**filters);assert page['release']['release_id']==release and page['ranking']==m,'Release changed during check';rows+=page['items']
        assert len(rows)==result['total']==len({s['id'] for s in rows})
        assert len(rows)>=a.min_results,'Not enough schools to exercise requested comparison'
        if a.zip_code:assert all(s['zip']==a.zip_code for s in rows)
        if mode!='name':
            ranked=[s for s in rows if s['ranking']['score'] is not None];scores=[s['ranking']['score'] for s in ranked];assert len(ranked)==m['ranked'];assert scores==sorted(scores,reverse=True);assert rows[:len(ranked)]==ranked
            # Recompute percentile direction directly from the published raw component values.
            for key in m['weights']:
                comps=[next(x for x in s['ranking']['components'] if x['key']==key) for s in ranked]
                for x in comps:
                    vals=[v['value'] for v in comps];n=len(vals)
                    below=sum(v<x['value'] if x['higher_is_preferred'] else v>x['value'] for v in vals)
                    expected=100*(below+.5*sum(v==x['value'] for v in vals))/n
                    assert abs(x['percentile']-expected)<=.011
            prev=None;pos=None
            for i,s in enumerate(ranked,1):
                r=s['ranking'];score=r['score'];assert 0<=score<=100
                if score!=prev:pos=i
                assert r['rank']==pos;prev=score
                assert abs(score-sum(x['weight']*x['percentile']/100 for x in r['components']))<=0.011
            # Independently check raw traffic components against school profiles for ZIP-scoped searches.
            if a.zip_code and m['weights'].get('traffic'):
                for s in ranked:
                    years=m['traffic_years'];pr=get('/schools/'+s['id'],radius=500);assert pr['release']['release_id']==release
                    near=[r for r in pr['nearby'] if r['year'] in years];assert len(near)==len(years)
                    assert s['ranking']['traffic_context']['ped_crashes']==sum(r['ped_crashes'] for r in near)
        reports.append({'requested':mode,'effective':m['mode'],'ranked':m['ranked'],'total':result['total']})
        if mode=='auto':selected={'ranking':m,'schools':[{'id':s['id'],'name':s['name'],'zip':s['zip'],'ranking':s['ranking']} for s in rows]}
    for priorities in ('100,0,0,0,0','0,0,100,0,0','35,20,20,15,10'):
        r=get('/schools',sort='family_match',priorities=priorities,limit=100,**filters)
        assert r['release']['release_id']==initial_release,'Release changed during custom priority checks'
        assert r['ranking']['priorities']==list(map(int,priorities.split(','))) and sum(r['ranking']['weights'].values()) in (0,100)
        assert all(s['ranking']['score'] is None or abs(s['ranking']['score']-sum(x['weight']*x['percentile']/100 for x in s['ranking']['components']))<=.011 for s in r['items'])
        reports.append({'requested':'family_match','priorities':priorities,'effective':r['ranking']['mode'],'ranked':r['ranking']['ranked'],'total':r['total']})
    raw=json.dumps({'passed':True,'mode':ready['mode'],'release_id':initial_release,'filters':filters,'checks':reports,'auto_results':selected if a.zip_code else None},indent=2)
    if a.output:a.output.write_text(raw+'\n',encoding='utf-8')
    print(raw)
