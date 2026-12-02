"""Versioned local snapshots. A complete candidate replaces the previous release atomically."""
import os, sqlite3, json, math, re
from pathlib import Path
from datetime import datetime, timezone

DATA = Path(os.environ.get('IFMS_DATA_DIR', Path(__file__).resolve().parents[1] / 'data')).resolve()
DB = DATA / 'release.sqlite'
BOROUGHS = {'M':'Manhattan','X':'Bronx','K':'Brooklyn','Q':'Queens','R':'Staten Island'}
DIRECTORY = 'https://infohub.nyced.org/reports/admissions-and-enrollment/directory-data'
SOURCES = [
 {'id':'directory','name':'NYC Public Schools • Elementary directory','url':DIRECTORY,'description':'School directory and admissions information. Grade eligibility and source dates are checked during import.'},
 {'id':'school_points','name':'NYCPS • School point locations','url':'https://data.cityofnewyork.us/d/jfju-ynrr','description':'Published 2024 geographic reference; exact DBN matching, not confirmation of present-day campus.'},
 {'id':'school_postal','name':'NYCPS • LCGMS school addresses','url':'https://infohub.nyced.org/in-our-schools/operations/lcgms','description':'Reported school ZIP and address by exact DBN; campus conflicts withheld. Source report vintage and building match limitations apply.'},
 {'id':'team','name':'Brandon, Simon and Ace • Historical project snapshots','url':'https://github.com/IIBrandonII/CTP-ACE-BRANDON-SIMON-PROJECT','description':'Separate historical snapshot audit and reviewed education metrics. Never merged into live traffic denominators.'},
 {'id':'crashes','name':'NYPD • Motor vehicle collisions — crashes','url':'https://data.cityofnewyork.us/d/h9gi-nx95','description':'Police-reported collisions, date and reported ZIP. Counts do not measure walking risk.'},
 {'id':'persons','name':'NYPD • Motor vehicle collisions — persons','url':'https://data.cityofnewyork.us/d/f55k-p6yu','description':'Pedestrian involvement, injury outcome and recorded age; unknown ages excluded from age shares.'},
 {'id':'ssec','name':'NYSED • School safety and educational climate','url':'https://www.nysed.gov/student-support-services/school-safety-and-educational-climate-ssec-incident-data','description':'Optional reviewed import of school-reported incident counts.'},
 {'id':'class','name':'NYCPS • Class size reports','url':'https://infohub.nyced.org/reports/government-reports/class-size-reports','description':'Optional reviewed grade-specific class-size measures.'},
 {'id':'survey','name':'NYCPS • NYC School Survey','url':'https://www.schools.nyc.gov/about-us/reports/school-quality/nyc-school-survey/','description':'Optional reviewed school climate and safety survey measures.'},
 {'id':'enrollment','name':'NYCPS • School quality and enrollment','url':'https://infohub.nyced.org/reports/students-and-schools/school-quality/information-and-data-overview','description':'Optional reviewed enrollment data.'},
 {'id':'cafeteria','name':'DOHMH • School cafeteria inspections','url':'https://data.cityofnewyork.us/d/5ery-qagt','description':'Optional reviewed facility-level inspection measures; not joined by school name.'},
 {'id':'311','name':'NYC • 311 service requests','url':'https://data.cityofnewyork.us/d/erm2-nwe9','description':'Future infrastructure context; not included in this release.'},
 {'id':'district','name':'NYC • School districts','url':'https://data.cityofnewyork.us/','description':'Future polygon analysis; administrative school district is not the same as ZIP.'},
 {'id':'school_quality','name':'NYCPS • School Quality Reports','url':'https://data.cityofnewyork.us/Education/School-Quality-Reports-Data/dnpx-dfnc','description':'Official schoolwide published indicators; exact report type, metric definition and academic period validated. Availability and suppression vary.'},
 {'id':'class_size_official','name':'NYCPS • June 2024–25 class-size detail','url':'https://infohub.nyced.org/docs/default-source/default-document-library/june-2024-25-class-size---school.xlsx','description':'Optional official general education K–5 school/grade class counts; weighted by classes, missing grades withheld.'},
 {'id':'family_reviewed','name':'Reviewed family evidence','url':'https://infohub.nyced.org/reports/students-and-schools/school-quality/school-quality-reports-and-resources','description':'Optional reviewed matched-cohort growth, cafeteria, survey and other aggregate indicators; inspect row-level source and method.'},
 {'id':'academics','name':'NYSED • School performance','url':'https://data.nysed.gov/','description':'Optional reviewed ELA and math proficiency measures.'},
]
SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE schools(id TEXT PRIMARY KEY,name TEXT NOT NULL,borough TEXT NOT NULL,zip TEXT,district TEXT,grades TEXT NOT NULL,address TEXT,lat REAL,lon REAL,website TEXT,phone TEXT,overview TEXT);
CREATE INDEX school_zip ON schools(zip); CREATE INDEX school_borough ON schools(borough);
CREATE TABLE traffic(scope TEXT NOT NULL,entity TEXT NOT NULL,year INTEGER NOT NULL,radius INTEGER NOT NULL DEFAULT 0,crashes INTEGER NOT NULL,ped_crashes INTEGER NOT NULL,ped_injured INTEGER NOT NULL,known_age INTEGER NOT NULL,child_injured INTEGER NOT NULL,youth_injured INTEGER NOT NULL,PRIMARY KEY(scope,entity,year,radius));
CREATE TABLE education(school_id TEXT REFERENCES schools(id),metric TEXT,period TEXT,value REAL,status TEXT NOT NULL,source_url TEXT NOT NULL,notes TEXT NOT NULL,PRIMARY KEY(school_id,metric,period));
CREATE TABLE provenance(source TEXT PRIMARY KEY,details TEXT NOT NULL);
'''
EDUCATION = {'enrollment':('Students enrolled','students','enrollment'), 'class_size':('Average class size','students per class','class'), 'survey_safety':('Positive safety survey responses','%','survey'), 'school_incidents':('Reported school incidents','incidents','ssec'), 'cafeteria_inspections':('Recorded cafeteria inspections','inspections','cafeteria'), 'cafeteria_violations':('Recorded cafeteria violations','violations','cafeteria'), 'ela_proficiency':('ELA proficiency','%','academics'), 'math_proficiency':('Math proficiency','%','academics')}
EDUCATION.update({'attendance_rate':('Average student attendance','%','school_quality'),'teacher_safety':('Teacher safety survey favorable responses','%','school_quality'),'economic_need':('Economic Need Index (context only)','%','school_quality')})
EDUCATION.update({'growth_ela':('Grade 3→5 ELA progress (starting Level 2)','%','school_quality'),'instruction_support':('Teacher survey: instructional leadership','%','school_quality'),'family_trust':('Parent survey: parent–teacher trust','%','school_quality'),'cafeteria_clear':('Inspections without recorded critical violations','%','cafeteria'),'chronic_absenteeism':('Chronic absenteeism','%','school_quality'),'incident_rate':('Reported incidents per 100 enrolled students','per 100 students','ssec'),'infrastructure_requests':('Reviewed infrastructure service requests','requests','311')})
from .family import FIT
EDUCATION.update({k:(label,'documented availability','family_reviewed') for k,label in FIT.items()})
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def connect(path=None):
    c=sqlite3.connect(DB if path is None else path, timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def reader():
    c=sqlite3.connect(f'{DB.as_uri()}?mode=ro',uri=True,timeout=10); c.row_factory=sqlite3.Row; return c
def meta(c): return {r['key']:json.loads(r['value']) for r in c.execute('SELECT * FROM metadata')}
def setmeta(c,**values): c.executemany('INSERT OR REPLACE INTO metadata VALUES (?,?)',[(k,json.dumps(v)) for k,v in values.items()])
def init(path):
    c=connect(path); c.executescript(SCHEMA); return c
def safeurl(s):
    from urllib.parse import urlsplit
    try:
        u=urlsplit(str(s)); return str(s) if u.scheme in ('https','http') and u.hostname and not u.username and not u.password else None
    except ValueError: return None
def coords(lat,lon):
    try:
        lat,lon=float(lat),float(lon)
        if 40.45<=lat<=40.95 and -74.30<=lon<=-73.65: return lat,lon
    except (TypeError,ValueError): pass
    return None,None
def zipcode(s):
    m=re.match(r'^([0-9]{5})(?:\.0|-\d{4})?$',str(s or '').strip()); return m.group(1) if m else None
def traffic_dict(r):
    d=dict(r); d['pedestrian_crash_share']=round(100*d['ped_crashes']/d['crashes'],2) if d['crashes'] else None
    d['child_injury_share']=round(100*d['child_injured']/d['known_age'],2) if d['known_age'] else None
    d['age_coverage']=round(100*d['known_age']/d['ped_injured'],2) if d['ped_injured'] else None
    return d
def status():
    try: return json.loads((DATA/'refresh-status.json').read_text())
    except (OSError,ValueError): return {'state':'not_started'}
def write_status(**v):
    DATA.mkdir(parents=True,exist_ok=True); t=DATA/'refresh-status.tmp'; t.write_text(json.dumps(v)); os.replace(t,DATA/'refresh-status.json')
