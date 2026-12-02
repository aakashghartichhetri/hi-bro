"""Regression coverage for the NYC publisher's text identifiers."""
import re
import httpx
import pytest
from ifms import ingest, store

HEX = '0000351833a29719489573552dabcf94'

@pytest.mark.parametrize('raw,expected', [(HEX, HEX), ('0001', '0001'), ('1','1'), (123, '123'), ('a-b_2','a-b_2')])
def test_preserve_source_identifier(raw, expected):
    assert ingest.source_id(raw) == expected

@pytest.mark.parametrize('raw', [None, '', ' ', True, 1.5, "x' OR 1=1", ' x'])
def test_invalid_source_identifier(raw):
    with pytest.raises(ValueError, match='identifier'):
        ingest.source_id(raw)

def test_text_keyset_and_exact_collision_join(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, 'PAGE', 2)
    crashes = [
        {'collision_id': HEX, 'zip_code': '10002', 'number_of_pedestrians_injured': '1'},
        {'collision_id': '0001', 'zip_code': '10002'},
        {'collision_id': '1', 'zip_code': '10003'},
        {'collision_id': 'abc99', 'zip_code': '10003', 'number_of_pedestrians_injured': '1'},
        {'collision_id': 'f00', 'zip_code': '10003'},
    ]
    persons = [
        {'unique_id':'00a', 'collision_id':HEX, 'person_age':'7', 'person_injury':'Injured'},
        {'unique_id':'00b', 'collision_id':'0001', 'person_age':'10', 'person_injury':'Unspecified'},
        {'unique_id':'00c', 'collision_id':'abc99', 'person_injury':'Injured'},
    ]
    cursors = []
    def handler(request):
        is_crash = 'h9gi-nx95' in request.url.path
        rows, key = (crashes,'collision_id') if is_crash else (persons,'unique_id')
        params = request.url.params
        if params['$select'] == 'count(*) as n':
            return httpx.Response(200,json=[{'n':str(len(rows))}])
        assert params['$order'] == key + ' ASC'
        match = re.search(rf" AND {key} > '([A-Za-z0-9_-]+)'$",params['$where'])
        if match:
            cursors.append((key,match[1]))
            rows = [r for r in rows if r[key] > match[1]]
        else:
            assert f' AND {key} >' not in params['$where']
        return httpx.Response(200,json=sorted(rows,key=lambda r:r[key])[:int(params['$limit'])])
    c = store.init(tmp_path/'release.sqlite')
    try:
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = ingest.rollup(c,client,2022,'2023-01-01')
        assert result['crashes'] == 5
        assert result['pedestrian_person_rows'] == 3
        assert result['unmatched_pedestrian_rows'] == 0
        assert result['injured_pedestrians'] == 2
        assert result['age_known'] == 1
        assert result['person_minus_crash_injury_count'] == 0
        assert cursors == [('collision_id','0001'),('collision_id','abc99'),('unique_id','00b')]
        city = c.execute("SELECT * FROM traffic WHERE scope='city'").fetchone()
        assert city['child_injured'] == 1
        assert city['ped_crashes'] == 3
        ziprow = c.execute("SELECT * FROM traffic WHERE scope='zip' AND entity='10003'").fetchone()
        assert ziprow['crashes'] == 3 and ziprow['ped_crashes'] == 1
    finally:
        c.close()
