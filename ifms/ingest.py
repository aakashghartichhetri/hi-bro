"""Live source import. Fail closed on schema drift; never replace a good release with a failed one."""
import argparse, csv, hashlib, io, json, logging, os, re, sqlite3, tempfile, time, math
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urljoin,urlsplit
import httpx
from openpyxl import load_workbook
from .store import *
from .demo import create as demo_create
from . import catalog
from . import reconciliation as reconcile
log=logging.getLogger('ifms.refresh')
CITY='https://data.cityofnewyork.us/resource/'
DEFAULT_DIRECTORY='https://infohub.nyced.org/docs/default-source/default-document-library/ose/fall-2026---es-directory-data-wgo.xlsx'
PAGE=50000

def norm(x): return re.sub(r'[^a-z0-9]','',str(x or '').lower())
def clean(x): return str(x).strip() if x is not None else ''
def value(row,*names): return next((row[norm(n)] for n in names if norm(n) in row and clean(row[norm(n)])),None)
def grade_tokens(s):
    s=clean(s).upper().replace('KINDERGARTEN','K').replace('PRE-K','PK').replace('PRE KINDERGARTEN','PK').replace('GRADE ','').replace('GRADES ','').replace('–','-').replace('—','-')
    # Range or explicit grade list; never infer from school name.
    m=re.fullmatch(r'\s*(PK|K|0K|\d{1,2})\s*(?:-|TO|THROUGH|THRU)\s*(K|0K|\d{1,2})\s*',s)
    def g(x): return -1 if x=='PK' else 0 if x in ('K','0K') else int(x)
    if m:
        lo,hi=g(m[1]),g(m[2])
        return set(range(lo,hi+1)) if -1<=lo<=hi<=12 else set()
    return {g(x) for x in re.findall(r'(?<![A-Z0-9])(?:PK|0K|K|0?[1-9]|1[0-2])(?![A-Z0-9])',s)}
def directory_rows(raw):
    if raw[:2]==b'PK':
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        try:
            for sheet in wb.worksheets:
                it=sheet.iter_rows(values_only=True)
                for i,line in enumerate(it):
                    keys=[norm(x) for x in line]
                    if set(keys)&{'dbn','schooldbn','schoolcode','locationcode','atscode','atssystemcode','schoolid','schoollocationcode','schooldbncode','schoolidentifier'} and set(keys)&{'schoolname','name','locationname','schoolprogramname','programname'}:
                        for row in it: yield dict(zip(keys,row))
                        break
                    if i>=100: break
        finally: wb.close()
    else:
        reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
        for row in reader: yield {norm(k):v for k,v in row.items()}
def parse_school(row):
    ident=catalog.dbn(row)
    if not re.fullmatch(r'\d{2}[MXKQR]\d{3}',ident): return None
    name=clean(value(row,'school name','schoolname','name','locationname','school program name','program name'))
    grades=clean(value(row,'grade span','gradespan','grades served','grades','grades final text','grades text','grade levels','grade range','school grades','grade offerings','grades offered','grades served in school','grades final','grade span served','grades currently served'))
    if not grades:
        # Accept explicitly grade-span-labeled year-specific columns, never admissions offer counts.
        candidates=[clean(v) for k,v in row.items() if re.fullmatch(r'(?:gradespan|gradesserved|gradesoffered|gradescurrentlyserved)(?:20\d{2}(?:(?:20)?\d{2})?)?',k) and clean(v)]
        if len(set(candidates))==1: grades=candidates[0]
    if not grades:
        low=value(row,'lowest grade','grade low','grade min'); high=value(row,'highest grade','grade high','grade max')
        if low is not None and high is not None: grades=f'{low}-{high}'
    if not name or not grade_tokens(grades)&set(range(6)): return None
    status=clean(value(row,'status','status descriptions')).lower()
    if status in ('closed','inactive'): return None
    lat,lon=coords(value(row,'latitude','lat'),value(row,'longitude','lon','lng'))
    return (ident,name,BOROUGHS[ident[2]],zipcode(value(row,'zip','zipcode','postcode','postal code','school zip','school zipcode','address zip','zip code','school address zip','school address zip code','school postal code','zip code of school')),ident[:2],grades,clean(value(row,'address','school address','primary address line 1','primary address','address line 1','street address','school street address','school address street','school address line 1')),lat,lon,safeurl(value(row,'website','school website','url','school url')),clean(value(row,'phone','telephone','school phone','phone number')),clean(value(row,'overview','school overview','description','school description'))[:2500])
def request(client,url,**kwargs):
    for attempt in range(4):
        try:
            r=client.get(url,**kwargs); r.raise_for_status(); return r
        except (httpx.TransportError,httpx.HTTPStatusError) as e:
            if isinstance(e,httpx.HTTPStatusError) and e.response.status_code not in (429,500,502,503,504): raise
            if attempt==3: raise
            time.sleep(2**attempt)
def directory_download(client):
    override=os.environ.get('IFMS_DIRECTORY_FILE')
    if override: return Path(override).read_bytes(),DIRECTORY,Path(override).name
    url=os.environ.get('IFMS_DIRECTORY_URL')
    if not url:
        # Choose newest elementary workbook on the official index, not a guessed calendar year.
        try:
            page=request(client,DIRECTORY).text
            links=re.findall(r'href\s*=\s*[\"\']([^\"\']+)[\"\']',page,re.I)
            candidates=[]
            for link in links:
                u=urljoin(DIRECTORY,link); p=urlsplit(u)
                if p.scheme=='https' and p.hostname in ('infohub.nyced.org','auth-infohub.nyced.org') and re.search(r'(?:es|elementary)[-_ ]+directory',p.path,re.I) and p.path.lower().endswith(('.xlsx','.csv')):
                    yrs=re.findall(r'20\d{2}',p.path); candidates.append((max(yrs,default='0000'),u))
            url=max(candidates)[1] if candidates else DEFAULT_DIRECTORY
        except httpx.HTTPError: url=DEFAULT_DIRECTORY
    if urlsplit(url).scheme!='https': raise ValueError('Directory URL must use HTTPS')
    return request(client,url).content,url,urlsplit(url).path.split('/')[-1]
def load_directory(c,client,*,capture=None):
    raw,url,label=directory_download(client); rows=[]; read=0; ids=set()
    if capture is not None: capture('directory-source'+('.xlsx' if raw.startswith(b'PK') else '.csv'),raw)
    for row in directory_rows(raw):
        read+=1; ident=catalog.dbn(row)
        if ident: ids.add(ident)
        school=parse_school(row)
        if school: rows.append(school)
    records,conflicts=catalog.merge_school_rows(rows,grade_tokens)
    # The old importer discarded all multi-program schools. Require explicit
    # coverage review instead of silently promoting a small admissions subset.
    minimum=int(os.environ.get('IFMS_MIN_SCHOOLS','500'))
    if len(records)<minimum: raise ValueError(f'Directory yielded {len(records)} eligible unique schools from {read} rows ({len(ids)} DBNs); expected at least {minimum}. Inspect actual workbook; do not lower threshold to hide data loss.')
    if len({s[2] for s in records.values()})!=5: raise ValueError('Directory is missing one or more boroughs')
    # Never attach a single point to a known ambiguous campus.
    grouped=defaultdict(list)
    for x in rows: grouped[x[0]].append(x)
    ambiguous={ident for ident,group in grouped.items() if len(catalog.address_keys(x[6] for x in group))>1 or len({(x[7],x[8]) for x in group if x[7] is not None})>1 or len({x[3] for x in group if x[3]})>1}
    points=None
    if any(not s[3] or s[7] is None for s in records.values()):
        points,source_detail=catalog.load_points(client,request)
        if capture is not None: capture('school-points.geojson',points.encode() if isinstance(points,str) else points)
        eligible={k:v for k,v in records.items() if k not in ambiguous}; detail=catalog.location_enrichment(eligible,points);records.update(eligible)
        c.execute('INSERT INTO provenance VALUES (?,?)',('school_points',json.dumps({'state':'loaded',**source_detail,**detail})))
    postalfile=os.getenv('IFMS_SCHOOL_LOCATIONS_FILE')
    if postalfile or sum(bool(s[3]) for s in records.values())/len(records)<.90:
        from .school_postal import enrich
        eligible={k:v for k,v in records.items() if k not in ambiguous}
        from .postal_fetch import resolve
        postalpath,operator=resolve(client,request,DATA)
        try:
            detail=enrich(eligible,postalpath,points);records.update(eligible)
            detail['ambiguous_admissions_dbns']=sorted(ambiguous)
            detail['eligible_catalog_count']=len(records)
            detail['operator_supplied_file']=operator
            if not operator: detail['filename']='publisher-download'
        finally:
            if not operator: postalpath.unlink(missing_ok=True)
        log.info('LCGMS ZIP enrichment: %s added; %s conflicts; %s missing DBNs',detail['zip_filled'],len(detail['conflicting_dbns']),len(detail['missing_dbns']))
        log.info('Postal reconciliation reasons: %s',detail.get('reason_counts',{}))
        c.execute('INSERT INTO provenance VALUES (?,?)',('school_postal',json.dumps({'state':'loaded',**detail})))
    n=len(records); nz=sum(bool(s[3]) for s in records.values()); nc=sum(s[7] is not None for s in records.values())
    if capture is not None: capture('catalog-coverage.json',json.dumps({'school_count':n,'zip_count':nz,'point_count':nc,'ambiguous_admissions_dbns':sorted(ambiguous)},indent=2).encode())
    if nz/n<.90 or nc/n<.90: raise ValueError(f'Catalog geographic coverage below 90%: {nz}/{n} ZIP, {nc}/{n} coordinates; candidate rejected. Supply current official LCGMS .xlsx or UTF-8 CSV using IFMS_SCHOOL_LOCATIONS_FILE if ZIP coverage is missing.')
    c.executemany('INSERT INTO schools VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',records.values())
    c.execute('INSERT INTO provenance VALUES (?,?)',('directory',json.dumps({'state':'loaded','url':url,'file':label,'sha256':hashlib.sha256(raw).hexdigest(),'retrieved_at':now(),'rows_read':read,'distinct_source_dbns':len(ids),'eligible_program_rows':len(rows),'schools':n,'ambiguous_sites':conflicts,'with_zip':nz,'with_coordinates':nc,'min_school_count':minimum,'operator_supplied_file':bool(os.getenv('IFMS_DIRECTORY_FILE')),'scope_note':'Admissions directory K–5 overlap; geographic coverage threshold is a heuristic, not completeness certification.'})))
    return n,label

def soda(client,dataset,**params):
    # Never attach the publisher token to directory overrides or other origins.
    headers={'X-App-Token':os.environ['SOCRATA_APP_TOKEN']} if os.environ.get('SOCRATA_APP_TOKEN') else {}
    return request(client,CITY+dataset+'.json',params=params,headers=headers).json()
def source_id(value):
    """Opaque publisher key: preserve all characters, including leading zeros.

    Current collision and person identifiers are ASCII text. Numeric fixture
    values are accepted losslessly; malformed or unexpected keys fail closed.
    The restricted alphabet is also safe in a quoted SoQL text literal.
    """
    if type(value) not in (str, int):
        raise ValueError('Missing or invalid source identifier')
    key = str(value)
    if not re.fullmatch(r'[A-Za-z0-9_-]+', key):
        raise ValueError('Missing or invalid source identifier')
    return key

def stream(client,dataset,where,key,columns):
    # Keyset pagination with count reconciliation. A changing upstream snapshot can fail safely.
    expected=int(soda(client,dataset,**{'$select':'count(*) as n','$where':where})[0]['n']); seen=0; last=None
    while True:
        clause=where+(f" AND {key} > '{last}'" if last is not None else '')
        page=soda(client,dataset,**{'$select':columns,'$where':clause,'$order':key+' ASC','$limit':PAGE})
        if not isinstance(page,list): raise ValueError('Unexpected source response')
        if not page: break
        for row in page:
            k=source_id(row.get(key))
            if last is not None and k<=last: raise ValueError('Duplicate or unsorted source key')
            last=k; seen+=1; yield row
        log.info('%s: %s / %s rows',dataset,f'{seen:,}',f'{expected:,}')
        if len(page)<PAGE: break
    if seen!=expected: raise ValueError(f'{dataset}: expected {expected} rows, received {seen}; retry snapshot')
def haversine(a,b,c,d):
    x=math.sin(math.radians(c-a)/2)**2+math.cos(math.radians(a))*math.cos(math.radians(c))*math.sin(math.radians(d-b)/2)**2
    return 12742000*math.asin(math.sqrt(min(1,x)))
def rollup(c,client,year,end):
    where=f"crash_date >= '{year}-01-01T00:00:00' AND crash_date < '{end}T00:00:00'"
    crashes={}; person_rows=orphans=0; crash_reported_injuries=0; crash_reported_fatalities=0; crash_hash=hashlib.sha256(); person_hash=hashlib.sha256()
    for row in stream(client,'h9gi-nx95',where,'collision_id','collision_id,zip_code,latitude,longitude,number_of_pedestrians_injured,number_of_pedestrians_killed'):
        crash_hash.update((json.dumps(row,sort_keys=True)+'\n').encode()); lat,lon=coords(row.get('latitude'),row.get('longitude')); injured=int(row.get('number_of_pedestrians_injured') or 0); killed=int(row.get('number_of_pedestrians_killed') or 0); crash_reported_injuries+=injured; crash_reported_fatalities+=killed; ped=injured+killed>0
        crashes[source_id(row.get('collision_id'))]=[zipcode(row.get('zip_code')),lat,lon,int(ped),0,0,0,0]
    if not crashes: raise ValueError(f'No collision records for {year}')
    for row in stream(client,'f55k-p6yu',where+" AND upper(person_type) = 'PEDESTRIAN'",'unique_id','unique_id,collision_id,person_age,person_injury'):
        person_hash.update((json.dumps(row,sort_keys=True)+'\n').encode()); person_rows+=1; record=crashes.get(source_id(row.get('collision_id')))
        if record is None: orphans+=1; continue
        record[3]=1
        if clean(row.get('person_injury')).lower()!='injured': continue
        record[4]+=1
        try: age=float(row.get('person_age'))
        except (ValueError,TypeError): continue
        if not (age.is_integer() and 0<=age<=120): continue
        record[5]+=1; record[6]+=int(5<=age<=11); record[7]+=int(age<18)
    if not person_rows or orphans: raise ValueError(f'Pedestrian source coverage needs review: {person_rows} rows, {orphans} unmatched collision IDs in {year}')
    zip_totals=defaultdict(lambda:[0]*6); bins=defaultdict(list); missing_zip=missing_coords=0
    for rec in crashes.values():
        z,lat,lon,*metrics=rec; counts=[1,*metrics]
        if z:
            for i,v in enumerate(counts): zip_totals[z][i]+=v
        else: missing_zip+=1
        if lat is not None: bins[(math.floor(lat*100),math.floor(lon*100))].append((lat,lon,counts))
        else: missing_coords+=1
    for z,v in zip_totals.items(): c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('zip',z,year,0,*v))
    # Citywide includes crashes with missing ZIP as well.
    city=[len(crashes)]+[sum(r[i] for r in crashes.values()) for i in range(3,8)]
    c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('city','NYC',year,0,*city))
    for school in c.execute('SELECT id,lat,lon FROM schools WHERE lat IS NOT NULL AND lon IS NOT NULL').fetchall():
        a,b=school['lat'],school['lon']; x,y=math.floor(a*100),math.floor(b*100); near={250:[0]*6,500:[0]*6}
        for i in range(x-1,x+2):
            for j in range(y-1,y+2):
                for lat,lon,counts in bins.get((i,j),[]):
                    dist=haversine(a,b,lat,lon)
                    for rad,v in near.items():
                        if dist<=rad:
                            for k,n in enumerate(counts): v[k]+=n
        for rad,v in near.items(): c.execute('INSERT INTO traffic VALUES (?,?,?,?,?,?,?,?,?,?)',('school',school['id'],year,rad,*v))
    return {'year':year,'end_exclusive':end,'crashes':len(crashes),'pedestrian_person_rows':person_rows,'unmatched_pedestrian_rows':orphans,'missing_zip_crashes':missing_zip,'missing_coordinate_crashes':missing_coords,'age_known':city[3],'injured_pedestrians':city[2],'crash_table_reported_pedestrian_injuries':crash_reported_injuries,'crash_table_reported_pedestrian_fatalities':crash_reported_fatalities,'person_minus_crash_injury_count':city[2]-crash_reported_injuries,'crash_projection_sha256':crash_hash.hexdigest(),'pedestrian_projection_sha256':person_hash.hexdigest()}

def load_education(c,path):
    if not path or not Path(path).exists(): return 0
    n=0
    with open(path,encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            metric=r['metric']; state=r['status']; url=safeurl(r['source_url']); notes=r['notes'].strip(); period=r['period'].strip()
            if metric not in EDUCATION or state not in ('available','partial','suppressed','not_available') or not url or not notes or not period: raise ValueError('Invalid reviewed education metric')
            v=float(r['value']) if state in ('available','partial') else None
            if v is not None and (not math.isfinite(v) or v<0 or (EDUCATION[metric][1]=='%' and v>100)): raise ValueError('Out-of-range education metric')
            if v is None and r['value'].strip(): raise ValueError('Unavailable or suppressed metric cannot contain a value')
            from .family import reviewed_record,FIT
            if metric in FIT and v is not None and v not in (0,1):raise ValueError('Reviewed program availability must be 0 or 1.')
            reviewed_record(metric,v,state,url,notes)
            c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',(r['school_id'],metric,period,v,state,url,notes)); n+=1
    return n

def refresh(mode='live',directory_only=False,years_back=4):
    DATA.mkdir(parents=True,exist_ok=True)
    lock=sqlite3.connect(DATA/'refresh-lock.sqlite',timeout=0)
    try:
        try: lock.execute('BEGIN EXCLUSIVE')
        except sqlite3.OperationalError: log.info('Refresh already running'); return False
        fd,name=tempfile.mkstemp(prefix='candidate-',suffix='.sqlite',dir=DATA); os.close(fd); path=Path(name)
        write_status(state='running',started_at=now(),mode=mode)
        events=[]; withheld=[]; requested=[]
        try:
            if DB.exists() and mode=='live' and directory_only:
                from contextlib import closing
                with closing(reader()) as old:
                    if meta(old).get('mode')=='live' and meta(old).get('traffic_available'): raise ValueError('Directory-only refresh would downgrade an existing full live release; use a separate data directory.')
            if mode=='demo' and DB.exists():
                from contextlib import closing
                with closing(reader()) as old:
                    if meta(old).get('mode')=='live': raise ValueError('Use a separate data directory for demo data')
            if mode=='demo' and os.getenv('IFMS_REQUIRE_LIVE','0')=='1': raise ValueError('Demo publishing is disabled in live-only environments')
            from contextlib import closing
            with closing(init(path)) as c, c:
                if mode=='demo': demo_create(c)
                else:
                    headers={'User-Agent':'iFindMySchool/1.0 (public data research)'}
                    with httpx.Client(timeout=90,follow_redirects=True,headers=headers) as client:
                        count,label=load_directory(c,client); coverage=[]; years=[]
                        log.info('Loaded %s schools from %s',count,label)
                        if DB.exists():
                            with closing(reader()) as previous:
                                old=meta(previous)
                                if old.get('mode')=='live' and count<.95*old.get('school_count',0): raise ValueError('Catalog shrank by more than 5%; review before publishing')
                        if not directory_only:
                            from zoneinfo import ZoneInfo
                            from datetime import datetime
                            today=datetime.now(ZoneInfo('America/New_York')).date(); start=max(2022,today.year-years_back)
                            if DB.exists():
                                with closing(reader()) as previous:
                                    old_years=meta(previous).get('years',[])
                                    if old_years: start=min(start,min(old_years))
                            for yr in range(start,today.year+1):
                                end=min(date(yr+1,1,1),today).isoformat()
                                if end<=f'{yr}-01-01': continue
                                log.info('Processing %s',yr); requested.append(yr)
                                result,event=reconcile.acquire_year(c,client,yr,end,rollup,log)
                                events.append(event); reconcile.save_report(DATA,events,'building')
                                if result is None: withheld.append(event)
                                else: coverage.append(result); years.append(yr)
                            if withheld and os.getenv('IFMS_STRICT_RECONCILIATION','0')=='1':
                                raise ValueError('Strict reconciliation requested: at least one reporting year disagrees. See traffic-reconciliation.json.')
                            if withheld and sum(reconcile.complete(r) for r in coverage)<reconcile.MIN_COMPLETE_IF_WITHHELD:
                                raise ValueError('Publisher disagreement: fewer than three complete reconciled years remain. See traffic-reconciliation.json.')
                            for source in ('crashes','persons'): c.execute('INSERT INTO provenance VALUES (?,?)',(source,json.dumps({'state':'loaded','retrieved_at':now(),'coverage':coverage,'note':'Reported records at retrieval; upstream may revise, ZIP and coordinate coverage incomplete.'})))
                    education_path=os.environ.get('IFMS_EDUCATION_CSV',str(DATA/'reviewed-education.csv'))
                    reviewed=load_education(c,education_path)
                    if DB.exists():
                        with closing(reader()) as previous:
                            old=meta(previous)
                            if old.get('mode')=='live' and old.get('reviewed_education_records',0)>0 and reviewed==0: raise ValueError('Reviewed education records would be lost; restore the reviewed CSV')
                    # Retain official education aggregates across traffic-only refreshes, exact DBN only.
                    from .education_sources import SOURCE as SQR_SOURCE
                    from .class_size_source import URL as CLASS_SOURCE
                    sqr_count=0; family_count=0
                    if DB.exists():
                        with closing(reader()) as previous:
                            if meta(previous).get('mode')=='live':
                                ids={r[0] for r in c.execute('SELECT id FROM schools')}
                                existing={(r[0],r[1],r[2]) for r in c.execute('SELECT school_id,metric,period FROM education')}
                                from .ranking import academic_period
                                existing={(sid,k,academic_period(p)) for sid,k,p in existing}
                                source_tokens=set()
                                for r in previous.execute('SELECT * FROM education WHERE source_url IN (?,?)',(SQR_SOURCE,CLASS_SOURCE)):
                                    token=(r['school_id'],r['metric'],academic_period(r['period']))
                                    if r['school_id'] in ids and token in source_tokens:raise ValueError('Ambiguous previous publisher education period; review before refresh')
                                    source_tokens.add(token)
                                    if r['school_id'] in ids and (r['school_id'],r['metric'],academic_period(r['period'])) not in existing:
                                        c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',tuple(r));sqr_count+=int(r['source_url']==SQR_SOURCE);existing.add((r['school_id'],r['metric'],academic_period(r['period'])))
                                from .publish_family import MARKER
                                from .address import address_key as address_norm
                                # Preserve separately reviewed evidence for unchanged school identity/campus.
                                newcamp={r['id']:(r['address'],r['zip']) for r in c.execute('SELECT id,address,zip FROM schools')}
                                oldcamp={r['id']:(r['address'],r['zip']) for r in previous.execute('SELECT id,address,zip FROM schools')}
                                for r in previous.execute('SELECT * FROM education WHERE notes LIKE ?',(MARKER+'%',)):
                                    sid=r['school_id']; token=(sid,r['metric'],academic_period(r['period']))
                                    if sid not in ids or token in existing:continue
                                    if (r['metric']=='cafeteria_clear' or r['metric'].startswith('fit_')) and (not newcamp[sid][0] or not oldcamp[sid][0] or newcamp[sid][1]!=oldcamp[sid][1] or address_norm(newcamp[sid][0])!=address_norm(oldcamp[sid][0])):continue
                                    c.execute('INSERT INTO education VALUES (?,?,?,?,?,?,?)',tuple(r));family_count+=1;existing.add(token)
                                for source in ('school_quality','class_size_official','family_reviewed',*[r[0] for r in previous.execute("SELECT source FROM provenance WHERE source GLOB 'school_quality_[0-9][0-9][0-9][0-9]'")]):
                                    prior=previous.execute('SELECT details FROM provenance WHERE source=?',(source,)).fetchone()
                                    if prior:
                                        detail=json.loads(prior[0]);detail['note']='Retained dated education evidence across traffic refresh; update from the original source.'
                                        if source=='family_reviewed':detail['records']=family_count
                                        c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',(source,json.dumps(detail)))
                    from .team import import_audit
                    team_path=os.getenv('IFMS_TEAM_AUDIT',str(DATA/'team-audit.json'))
                    import_audit(c,team_path)
                    if DB.exists() and not Path(team_path).exists():
                        with closing(reader()) as previous:
                            if meta(previous).get('mode')=='live' and previous.execute("SELECT 1 FROM provenance WHERE source='team' AND json_extract(details,'$.state')='historical_audit'").fetchone(): raise ValueError('Historical team audit would be lost; restore team-audit.json')
                    if reviewed:
                        for metric,n in c.execute('SELECT metric,count(*) FROM education WHERE source_url NOT IN (?,?) GROUP BY metric',(SQR_SOURCE,CLASS_SOURCE)).fetchall():
                            source=EDUCATION[metric][2]
                            prior=c.execute('SELECT details FROM provenance WHERE source=?',(source,)).fetchone()
                            details=json.loads(prior[0]) if prior else {'state':'reviewed_import','retrieved_at':now(),'sha256':hashlib.sha256(Path(education_path).read_bytes()).hexdigest(),'records':0,'note':'Operator-supplied reviewed records; original source URLs and notes are stored per metric.'}
                            details['records']=details.get('records',0)+n
                            c.execute('INSERT OR REPLACE INTO provenance VALUES (?,?)',(source,json.dumps(details)))
                    setmeta(c,mode='live',created_at=now(),release_id='live-'+now(),school_count=count,years=years,directory_period=label,traffic_available=not directory_only,coverage='Reported records available from the publisher at refresh time; not an independent completeness certification.',reviewed_education_records=reviewed,school_quality_records=sqr_count,family_reviewed_records=family_count,traffic_coverage=coverage,reconciliation_policy=reconcile.POLICY,requested_traffic_years=requested,withheld_traffic_periods=withheld)
                from .analytics import evidence
                report=evidence(c)
                if mode=='live' and not directory_only and not all(report['catalog_quality']['gates'].values()): raise ValueError('Candidate catalog/proximity quality gates failed')
                if mode=='live' and not directory_only and not reconcile.policy_ok(meta(c)): raise ValueError('Traffic reconciliation policy failed; see traffic-reconciliation.json')
                if not report['checks_passed']: raise ValueError('Candidate failed aggregate audit: '+str([x for x in report['checks'] if not x['passed']]))
                check=c.execute('PRAGMA integrity_check').fetchone()[0]
                if check!='ok': raise ValueError('Database integrity check failed')
            if events: reconcile.save_report(DATA,events,'candidate_validated')
            os.replace(path,DB)
            # A diagnostic-write failure after atomic replacement must not falsely report rollback.
            try:
                if events: reconcile.save_report(DATA,events,'published_with_exclusions' if withheld else 'published')
            except OSError: log.warning('Release published; could not finalize diagnostic file')
            write_status(state='succeeded',finished_at=now(),mode=mode,withheld_years=[r['year'] for r in withheld]); log.info('Published %s release to %s',mode,DB); return True
        except Exception as exc:
            try:
                if events: reconcile.save_report(DATA,events,'rejected')
            except OSError: log.warning('Could not finalize rejected candidate diagnostics')
            log.exception('Refresh failed; previous release retained'); write_status(state='failed',finished_at=now(),mode=mode,error=type(exc).__name__,message='Refresh did not pass validation. Previous release retained. See operator logs.'); return False
        finally:
            if path.exists(): path.unlink()
    finally: lock.close()

def main():
    logging.basicConfig(level=logging.INFO); logging.getLogger('httpx').setLevel(logging.WARNING); p=argparse.ArgumentParser(); p.add_argument('--demo',action='store_true'); p.add_argument('--directory-only',action='store_true'); p.add_argument('--years-back',type=int,choices=range(1,9),default=4); a=p.parse_args()
    raise SystemExit(0 if refresh('demo' if a.demo else 'live',a.directory_only,a.years_back) else 1)
if __name__=='__main__': main()
