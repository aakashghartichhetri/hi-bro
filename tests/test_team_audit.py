from scripts.audit_team_data import audit


def test_exact_legacy_identifier_join_and_coverage(tmp_path):
    (tmp_path/'crashes.csv').write_text('COLLISION_ID,CRASH_DATE,NUMBER OF PEDESTRIANS INJURED\n001,01/01/2022,1\n1,01/02/2022,0\nabc,2023-01-01,1\n')
    (tmp_path/'persons_under18.csv').write_text('UNIQUE_ID,COLLISION_ID,CRASH_DATE,PERSON_TYPE\np1,001,01/01/2022,Pedestrian\np2,missing,01/02/2022,Pedestrian\np2,missing,01/02/2022,Pedestrian\n')
    r=audit(tmp_path)
    assert r['files'][0]['observed_year_rows']=={2022:2,2023:1}
    assert r['files'][1]['duplicate_keys']==1
    assert r['files'][1]['under18_label'] is True
    assert r['collision_pairs'][0]['matched']==1 and r['collision_pairs'][0]['unmatched']==1
    assert r['publication_approved'] is False
