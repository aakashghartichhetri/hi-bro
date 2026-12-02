#!/usr/bin/env python3
"""Convert the official NYC school-point shapefile ZIP into iFMS GeoJSON.
Read-only on source; no access to the application database. Requires pyshp and pyproj.
"""
import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path
import shapefile
from pyproj import CRS, Transformer

DBN = re.compile(r'\d{2}[MXKQR]\d{3}')
DBN_ALIASES = ('dbn','schooldbn','schoolcode','atssystemcode','atssystem','atscode','ats','schoolid','schoollocationcode','locationcode','locationco','locationc','atssystemc','schooldbncode','schoolidentifier')
ZIP_ALIASES = ('zip','zipcode','postcode','postalcode','schoolzip','schoolzipc','zipcode5')
ADDRESS_ALIASES = ('address','primaryaddress','primaryadd','primaryadr','primaryaddressline1','streetaddress','streetaddr','locaddress','locationaddress','address1','locationad','streetadd')

def norm(s): return re.sub(r'[^a-z0-9]', '', str(s).lower())

def convert(raw, *, dbn_field=None, zip_field=None, address_field=None):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist() if not n.startswith('__MACOSX/') and not n.endswith('/') ]
        entries = {n.lower(): n for n in names}
        if len(entries) != len(names): raise ValueError('Duplicate archive member names')
        stems = [n[:-4] for n in entries if n.endswith('.shp') and all(n[:-4]+x in entries for x in ('.dbf','.shx','.prj'))]
        if len(stems) != 1:
            raise ValueError(f'Expected one complete shapefile with .shp/.shx/.dbf/.prj; found {len(stems)}. Archive files: {list(entries)[:30]}')
        stem=stems[0]
        def read(ext):
            info=z.getinfo(entries[stem+ext]);
            if info.file_size > 100_000_000: raise ValueError('Unexpectedly large shapefile member')
            return z.read(info)
        transform=Transformer.from_crs(CRS.from_wkt(read('.prj').decode('utf-8-sig')), 'EPSG:4326', always_xy=True)
        encoding='utf-8'
        if stem+'.cpg' in entries:
            encoding=read('.cpg').decode('ascii').strip()
            if encoding == '65001': encoding='utf-8'
            elif encoding.isdigit(): encoding='cp'+encoding
        reader=shapefile.Reader(shp=io.BytesIO(read('.shp')),shx=io.BytesIO(read('.shx')),dbf=io.BytesIO(read('.dbf')),encoding=encoding,encodingErrors='strict')
        try:
            fields=[f[0] for f in reader.fields[1:]]
            normalized={norm(f):f for f in fields}
            def select(override,aliases):
                if override:
                    if norm(override) not in normalized: raise ValueError(f'Unknown field {override!r}; available: {fields}')
                    return [normalized[norm(override)]]
                return [normalized[k] for k in aliases if k in normalized]
            idfields=select(dbn_field,DBN_ALIASES); zfields=select(zip_field,ZIP_ALIASES); afields=select(address_field,ADDRESS_ALIASES)
            if not idfields: raise ValueError(f'No recognized DBN field. Available fields: {fields}. Use --dbn-field only after confirming its meaning in the publisher data dictionary.')
            features=[]; skipped=0; zip_count=0; all_ids=set()
            for item in reader.iterShapeRecords():
                rec=item.record.as_dict(); ids={str(rec.get(f,'')).strip().upper() for f in idfields}; ids={v for v in ids if DBN.fullmatch(v)}
                if len(ids)!=1 or item.shape.shapeType not in (1,11,21) or len(item.shape.points)!=1:
                    skipped+=1; continue
                ident=next(iter(ids)); lon,lat=transform.transform(*item.shape.points[0][:2])
                if not (40.45<=lat<=40.95 and -74.30<=lon<=-73.65): skipped+=1; continue
                def first(cols): return next((str(rec[f]).strip() for f in cols if rec.get(f) is not None and str(rec[f]).strip()),'')
                zips={m.group(1) for f in zfields if (m:=re.fullmatch(r'(\d{5})(?:\.0|-\d{4})?',str(rec.get(f,'')).strip()))}
                if len(zips)>1: skipped+=1;continue
                addresses={str(rec[f]).strip() for f in afields if rec.get(f) is not None and str(rec[f]).strip()}
                if len({norm(a) for a in addresses})>1: skipped+=1;continue
                postal=next(iter(zips),'');zip_count+=bool(postal);all_ids.add(ident)
                props={'dbn':ident,'zip':postal,'address':first(afields)}
                bfields=[normalized[k] for k in ('buildingc','buildingcode','primarybuildingcode') if k in normalized]
                bvals={str(rec.get(f,'')).strip().upper() for f in bfields if rec.get(f) is not None and str(rec.get(f)).strip()}
                if len(bvals)>1: skipped+=1;continue
                if bvals: props['building_code']=next(iter(bvals))
                features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[lon,lat]},'properties':props})
            if not features: raise ValueError(f'No usable points with exact school DBNs. Fields: {fields}')
            report={'archive_sha256':hashlib.sha256(raw).hexdigest(),'shapefile':stem,'fields':fields,'dbn_fields':idfields,'zip_fields':zfields,'address_fields':afields,'point_features':len(features),'distinct_dbns':len(all_ids),'features_with_zip':zip_count,'skipped_rows':skipped}
            return {'type':'FeatureCollection','features':features},report
        finally: reader.close()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--dbn-field');p.add_argument('--zip-field');p.add_argument('--address-field');a=p.parse_args()
    if a.archive.resolve()==a.output.resolve(): p.error('Output must be separate from input')
    try:
        obj,report=convert(a.archive.read_bytes(),dbn_field=a.dbn_field,zip_field=a.zip_field,address_field=a.address_field)
        a.output.parent.mkdir(parents=True,exist_ok=True)
        a.output.write_text(json.dumps(obj,allow_nan=False),encoding='utf-8')
        a.output.with_suffix('.report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2)); print('Saved',a.output)
    except Exception as e: print(f'Conversion failed: {e}',file=sys.stderr);return 1
    return 0
if __name__=='__main__': raise SystemExit(main())
