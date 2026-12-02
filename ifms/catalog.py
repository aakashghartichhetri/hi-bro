"""Catalog helpers. School identities are exact DBNs, not names or building IDs."""
import json,re,hashlib,os
from pathlib import Path
from collections import defaultdict
from .store import coords,zipcode,now
from .address import address_key, address_keys
POINT_URL='https://data.cityofnewyork.us/download/jfju-ynrr/application/x-zip-compressed'
LEGACY_POINT_URL='https://data.cityofnewyork.us/api/geospatial/jfju-ynrr?method=export&format=GeoJSON'
POINT_SOURCE='https://data.cityofnewyork.us/d/jfju-ynrr'

def norm(s): return re.sub(r'[^a-z0-9]','',str(s or '').lower())
def get(row,*keys):
    for k in keys:
        v=row.get(norm(k))
        if v is not None and str(v).strip(): return v
    return None

def dbn(row):
    for k in ('dbn','schooldbn','schoolcode','atssystemcode','atscode','schoolid','schoollocationcode','locationcode','schooldbncode','schoolidentifier'):
        v=str(get(row,k) or '').strip().upper()
        if re.fullmatch(r'\d{2}[MXKQR]\d{3}',v): return v
    return ''

def point_index(raw):
    obj=json.loads(raw)
    if obj.get('type')!='FeatureCollection' or not isinstance(obj.get('features'),list): raise ValueError('School points must be GeoJSON FeatureCollection')
    idx=defaultdict(set)
    for f in obj['features']:
        row={norm(k):v for k,v in (f.get('properties') or {}).items()}
        ident=dbn(row); geom=f.get('geometry') or {}; xy=geom.get('coordinates')
        if not ident or geom.get('type')!='Point' or not isinstance(xy,list) or len(xy)<2: continue
        lat,lon=coords(xy[1],xy[0]); z=zipcode(get(row,'zip','zipcode','postcode','postalcode')); addr=str(get(row,'address','primaryaddress','primaryaddressline1','streetaddress','locaddress','locationaddress','address1') or '').strip()
        if lat is not None: idx[ident].add((lat,lon,z,addr))
    return idx

def location_enrichment(records,raw):
    idx=point_index(raw); matched=conflict=0; missing=[]; used=[]
    for ident,s in list(records.items()):
        if s[7] is not None and s[3]: continue
        candidates=idx.get(ident,set())
        # Multiple distinct locations are not a primary-site determination.
        positions={(a,b) for a,b,_,_ in candidates}
        if len(positions)!=1:
            if candidates: conflict+=1
            else: missing.append(ident)
            continue
        a,b=next(iter(positions)); zset={z for _,_,z,_ in candidates if z}; aset={addr for _,_,_,addr in candidates if addr}
        if len(zset)>1 or len(address_keys(aset))>1 or (s[3] and zset and s[3] not in zset) or (s[6] and aset and address_key(s[6]) not in address_keys(aset)): conflict+=1; continue
        if s[7] is not None and (abs(s[7]-a)>0.001 or abs(s[8]-b)>0.001): conflict+=1;continue
        t=list(s); t[3]=s[3] or (next(iter(zset)) if len(zset)==1 else None); t[6]=s[6] or (next(iter(aset)) if len(aset)==1 else ''); t[7]=s[7] if s[7] is not None else a;t[8]=s[8] if s[8] is not None else b;records[ident]=tuple(t);matched+=1;used.append(ident)
    return {'matched':matched,'conflicts':conflict,'no_point_match':len(missing),'point_matched_dbns':used,'sha256':hashlib.sha256(raw).hexdigest(),'retrieved_at':now(),'source':POINT_SOURCE,'note':'2024-published school-point source; exact DBN, unique coordinates, no conflicting supplied address/ZIP. Historical location reference, not proof of a current campus.'}

def merge_school_rows(rows,grade_tokens):
    """Admissions rows are program-grain. Keep one school, flag conflicting fields.
    Conflicting names are not discarded: select the deterministic most frequent
    name; grades union only explicitly reported grades; never invent intervals.
    Geography is withheld for conflicting sites.
    """
    from collections import Counter
    groups=defaultdict(list)
    for s in rows: groups[s[0]].append(s)
    result={}; conflicts=0
    for ident,group in groups.items():
        s=list(group[0]); s[1]=sorted(Counter(x[1] for x in group).items(),key=lambda x:(-x[1],x[0]))[0][0]
        grades=set().union(*(grade_tokens(x[5]) for x in group)); s[5]=','.join('PK' if g==-1 else 'K' if g==0 else str(g) for g in sorted(grades))
        for i in (3,6,9,10,11):
            vals={x[i] for x in group if x[i]};s[i]=sorted(vals)[0] if len(vals)==1 or (i==6 and vals and len(address_keys(vals))==1) else None if i in (3,9) else ''
        pts={(x[7],x[8]) for x in group if x[7] is not None}; addresses=address_keys(x[6] for x in group); zips={x[3] for x in group if x[3]}
        if len(pts)>1 or len(addresses)>1 or len(zips)>1:
            s[7]=s[8]=None;s[3]=None;s[6]='';conflicts+=1
        else:s[7],s[8]=next(iter(pts)) if pts else (None,None)
        result[ident]=tuple(s)
    return result,conflicts


def load_points(client, request):
    """Acquire the documented publisher ZIP, or a reviewed local ZIP/GeoJSON.

    Do not retry the unsupported legacy GeoJSON export on HTTP 400. Explicit
    local overrides are never silently replaced by other data sources.
    """
    pointfile=os.getenv('IFMS_SCHOOL_POINTS_FILE')
    url=POINT_URL
    try:
        raw=Path(pointfile).read_bytes() if pointfile else request(client,url).content
    except Exception as exc:
        raise ValueError(f'School point source unavailable ({exc}). Download the official ZIP from {url} and set IFMS_SCHOOL_POINTS_FILE to its absolute path. No legacy GeoJSON endpoint is required.') from exc
    if len(raw)>150_000_000: raise ValueError('School point download exceeds size limit')
    detail={'source_url':url,'operator_supplied_file':bool(pointfile),'source_sha256':hashlib.sha256(raw).hexdigest()}
    if raw[:2]==b'PK':
        from .school_points import convert
        try:
            obj,report=convert(raw,dbn_field=os.getenv('IFMS_POINTS_DBN_FIELD'),zip_field=os.getenv('IFMS_POINTS_ZIP_FIELD'),address_field=os.getenv('IFMS_POINTS_ADDRESS_FIELD'))
        except Exception as exc:
            raise ValueError(f'School point shapefile conversion failed: {exc}') from exc
        raw=json.dumps(obj,allow_nan=False,separators=(',',':')).encode()
        detail.update(source_format='shapefile_zip',conversion=report)
    else:
        detail['source_format']='geojson'
    try:
        if not point_index(raw): raise ValueError('No usable school DBN/coordinate pairs')
    except Exception as exc:
        raise ValueError(f'Invalid school point data: {exc}. Expected official shapefile ZIP or valid GeoJSON.') from exc
    return raw,detail
