from contextlib import closing
from copy import deepcopy
import pytest
from ifms.profile_view import current_records
from ifms import store
from test_app import client, env


def row(metric='ela_proficiency', value=80, period='2024–2025', status='available', unit='%'):
    return dict(metric=metric, label=metric, value=value, period=period, status=status, unit=unit,
                source_url='https://infohub.nyced.org/example', notes='Fixture')


def test_latest_only_does_not_overwrite_raw():
    rows=[row(value=73,period='2023-24'),row(value=87)]
    raw=deepcopy(rows)
    assert current_records(rows,'live')[0]['value']==87
    assert rows==raw


def test_no_stale_fallback_for_suppressed_current_year():
    rows=[row(value=73,period='2023–2024'),row(value=None,status='suppressed')]
    result=current_records(rows,'live')[0]
    assert result['value'] is None and result['status']=='suppressed'


def test_duplicate_normalized_latest_period_is_ambiguous():
    result=current_records([row(period='2024-25'),row(period='2024–2025')],'live')[0]
    assert result['value'] is None and result['status']=='ambiguous_period'


@pytest.mark.parametrize('value,metric,unit,status,mode,expected',[
    (0,'ela_proficiency','%','available','live',0),
    (0,'fit_stem','documented availability','available','live',0),
    (0,'class_size','students per class','available','live',None),
    (101,'ela_proficiency','%','available','live',None),
    (2,'fit_stem','documented availability','available','live',None),
    (80,'ela_proficiency','%','demo','live',None),
    (80,'ela_proficiency','%','demo','demo',80),
    (80,'ela_proficiency','%','partial','live',None),
    (80,'growth_ela','%','available','live',None),
])
def test_display_validation(value,metric,unit,status,mode,expected):
    assert current_records([row(metric,value,status=status,unit=unit)],mode)[0]['value']==expected


def test_unorderable_legacy_periods_require_review():
    r=current_records([row(period='2024'),row(period='2024–2025')],'live')[0]
    assert r['status']=='ambiguous_period' and r['value'] is None


def test_profile_api_preserves_history_and_all_missing(client):
    with closing(store.connect()) as c,c:
        c.execute("DELETE FROM education WHERE school_id='D001'")
        c.execute("INSERT INTO education VALUES (?,?,?,?,?,?,?)",('D001','ela_proficiency','2023–2024',81,'demo','https://infohub.nyced.org/example','Fixture'))
        c.execute("INSERT INTO education VALUES (?,?,?,?,?,?,?)",('D001','ela_proficiency','2024–2025',None,'suppressed','https://infohub.nyced.org/example','Fixture'))
    r=client.get('/api/v1/schools/D001').json()
    assert len([x for x in r['education'] if x['metric']=='ela_proficiency'])==2
    assert len(r['education_summary'])==len(store.EDUCATION)
    assert all(x['value'] is None for x in r['education_summary'])
    assert client.get('/api/v1/compare?ids=D001,D002').json()['items'][0]['education_summary']==r['education_summary']


def test_compact_profile_and_compare_omit_repeated_payload(client):
    full=client.get('/api/v1/schools/D001').json()
    compact=client.get('/api/v1/schools/D001?view=compact').json()
    assert 'education' not in compact and compact=={k:v for k,v in full.items() if k!='education'}
    full=client.get('/api/v1/compare?ids=D001,D002').json()
    compact=client.get('/api/v1/compare?ids=D001,D002&view=compact').json()
    assert compact['release']==full['release']
    assert compact['items']==[{k:v for k,v in row.items() if k not in ('education','release','zip_traffic')} for row in full['items']]
    assert client.get('/api/v1/schools/D001?view=invalid').status_code==422
