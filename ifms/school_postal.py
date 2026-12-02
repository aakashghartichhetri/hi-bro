"""Reviewed LCGMS postal enrichment; no name or nearest-point guessing."""
import codecs, csv, hashlib, io, json, re
from collections import defaultdict, Counter
from pathlib import Path
from html.parser import HTMLParser
from openpyxl import load_workbook
from .catalog import norm, point_index
from .address import address_key, address_keys
from .store import zipcode, now

SOURCE = 'https://infohub.nyced.org/in-our-schools/operations/lcgms'
IDS = ('atssystemcode','atscode','ats','dbn','schooldbn','schoolcode')
ZIPS = ('zip','zipcode','postalcode','postcode','primaryzipcode','primaryzip','schoolzip','schoolzipcode')
ADDR = ('primaryaddress','primaryaddressline1','address','addressline1','streetaddress','schooladdress')
BUILD = ('primarybuildingcode','buildingcode','buildingc')
STATUS = ('statusdescriptions','statusdescription','status')

def text(v): return '' if v is None else str(v).strip()
def values(row, keys): return {text(row.get(k)) for k in keys if text(row.get(k))}
def school_id(row):
    ids = {s.upper() for s in values(row, IDS)}
    return next(iter(ids)) if len(ids)==1 and re.fullmatch(r'\d{2}[MXKQR]\d{3}',next(iter(ids))) else None

class ReportHTML(HTMLParser):
    """Parse the publisher's HTML table export without executing markup.

    LCGMS omits many closing TR tags. New rows/cells implicitly close
    preceding ones, as HTML permits. Never read scripts or external URLs.
    """
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.table=False; self.row=None; self.cell=None; self.rows=[]; self.tables=[]; self.ignored=0
    def finish_cell(self):
        if self.cell is not None:
            self.row.append(''.join(self.cell).strip()); self.cell=None
    def finish_row(self):
        self.finish_cell()
        if self.row is not None:
            if self.row: self.rows.append(self.row)
            self.row=None
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'): self.ignored+=1; return
        if self.ignored: return
        if tag=='table':
            if self.table: raise ValueError('Nested tables are not supported in school report')
            self.table=True; self.rows=[]
        elif self.table and tag=='tr': self.finish_row(); self.row=[]
        elif self.table and tag in ('td','th') and self.row is not None:
            if any(k in ('rowspan','colspan') and v!='1' for k,v in attrs): raise ValueError('Spanning cells are not supported in school report')
            self.finish_cell(); self.cell=[]
        elif tag=='br' and self.cell is not None: self.cell.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style'):
            self.ignored=max(0,self.ignored-1); return
        if self.ignored: return
        if tag in ('td','th'): self.finish_cell()
        elif tag=='tr': self.finish_row()
        elif tag=='table' and self.table:
            self.finish_row(); self.tables.append(self.rows); self.table=False
    def handle_data(self,data):
        if not self.ignored and self.cell is not None: self.cell.append(data)

def tables(raw):
    if raw[:2] == b'PK':
        wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=True)
        try:
            for sheet in wb.worksheets:
                yield sheet.title, sheet.iter_rows(values_only=True)
        finally: wb.close()
    elif raw.startswith(bytes.fromhex('d0cf11e0')):
        raise ValueError('Legacy Excel report: open in Excel or Numbers and save as genuine .xlsx or UTF-8 CSV; do not just rename the file.')
    else:
        # Excel-compatible text exports may be UTF-16 tab-delimited, even
        # if the filename is .xlsx. Detect bytes, not the filename.
        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            encoding = 'utf-32'
        elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = 'utf-16'
        else:
            encoding = 'utf-8-sig'
        try:
            decoded = raw.decode(encoding)
        except UnicodeError as exc:
            raise ValueError('Unsupported school report encoding. Save as genuine .xlsx or UTF-8 CSV, or UTF-16 text with a byte-order mark.') from exc
        if '\x00' in decoded: raise ValueError('School report contains invalid NUL characters')
        if decoded.lstrip().startswith('<'):
            parser=ReportHTML(); parser.feed(decoded); parser.close()
            if parser.table: raise ValueError('Truncated HTML school report')
            if not parser.tables: raise ValueError('No HTML tables in school report')
            for i, rows in enumerate(parser.tables):
                yield f'HTML table {i+1} ({encoding})', iter(rows)
            return
        # Look for the required header fields, not just the most frequent
        # punctuation; addresses and preamble lines can contain commas.
        matches = []
        for delimiter in (',', '\t', ';'):
            try:
                for i, row in enumerate(csv.reader(io.StringIO(decoded, newline=''), delimiter=delimiter)):
                    fields = {norm(v) for v in row}
                    if fields.intersection(IDS) and fields.intersection(ZIPS):
                        matches.append(delimiter)
                        break
                    if i >= 100:
                        break
            except csv.Error:
                continue
        if len(matches) != 1:
            raise ValueError('Could not identify one CSV/TSV school report header with exact DBN and ZIP columns. Check the original report headers or save as genuine .xlsx.')
        delimiter = matches[0]
        label = 'TSV' if delimiter == '\t' else 'CSV'
        yield f'{label} ({encoding})', csv.reader(io.StringIO(decoded, newline=''), delimiter=delimiter)

def load(path):
    path=Path(path);raw=path.read_bytes()
    if len(raw)>100_000_000: raise ValueError('Unexpectedly large school location file')
    idx=defaultdict(set); headers=[]; scanned=0; skipped=0
    for sheet, rows in tables(raw):
        for i, row in enumerate(rows):
            fields=[norm(v) for v in row]
            if set(fields)&set(IDS) and set(fields)&set(ZIPS):
                nonempty=[f for f in fields if f]
                if len(nonempty)!=len(set(nonempty)): raise ValueError(f'Duplicate normalized headers in {sheet}')
                headers.append({'sheet':sheet,'fields':fields})
                for vals in rows:
                    scanned+=1
                    if sheet.startswith('HTML table') and len(vals)!=len(fields):
                        raise ValueError(f'HTML school report row {scanned} has {len(vals)} cells; expected {len(fields)}')
                    r=dict(zip(fields,vals));ident=school_id(r)
                    statuses={s.lower() for s in values(r,STATUS)}
                    zips={z for s in values(r,ZIPS) if (z:=zipcode(s))}
                    addresses=values(r,ADDR);buildings={s.upper() for s in values(r,BUILD)}
                    if not ident or (statuses and statuses!={'open'}) or len(zips)!=1 or len(address_keys(addresses))>1 or len(buildings)>1:
                        skipped+=1;continue
                    idx[ident].add((next(iter(zips)),sorted(addresses)[0] if addresses else '',next(iter(buildings),'') ))
                break
            if i>=100: break
    if not headers or not idx: raise ValueError('No usable LCGMS DBN and ZIP pairs. Report must contain ATS_System_Code (or DBN) and ZIP. Check actual headers.')
    report={'source_url':SOURCE,'filename':path.name,'sha256':hashlib.sha256(raw).hexdigest(),'processed_at':now(),'headers':headers,'rows_read':scanned,'rows_skipped':skipped,'distinct_dbns':len(idx),'operator_supplied_file':True}
    manifest=path.with_suffix('.provenance.json')
    if manifest.is_file():
        info=json.loads(manifest.read_text(encoding='utf-8'))
        if info.get('snapshot_sha256')!=report['sha256'] or info.get('distinct_dbns')!=len(idx):
            raise ValueError('Postal snapshot provenance mismatch; restore the original snapshot or remove its obsolete manifest when replacing the file.')
        report['derived_snapshot']=info
    return idx,report

def enrich(records, path, points=None):
    """Join by exact school DBN; use LCGMS as the postal source of record.

    A matching primary building code in the independent point file confirms
    the source pair identifies the same building (not that it is still open).
    In that case LCGMS address/ZIP take precedence over free-text admissions
    address labels. If codes are missing, require matching normalized street
    text whenever both sources provide it. Never resolve conflicting building
    codes or multiple postal locations by picking an arbitrary candidate.
    """
    idx, report=load(path); buildings=defaultdict(set)
    positions=point_index(points) if points else {}
    if points:
        for feature in json.loads(points)['features']:
            props={norm(k):v for k,v in (feature.get('properties') or {}).items()}
            ident=school_id(props)
            if ident: buildings[ident].update(s.upper() for s in values(props,BUILD))
    filled=0;addresses_filled=0;missing=[];conflicts=[];building_matches=0;unconfirmed=0
    reason_counts=Counter(); details={}; overrides=[]; matched=0
    for ident,s in sorted(records.items()):
        candidates=idx.get(ident,set())
        if not candidates:
            if not s[3]: missing.append(ident)
            reason_counts['no_postal_dbn_match']+=1
            details[ident]=['no_postal_dbn_match']
            continue
        matched+=1
        postal={a for a,_,_ in candidates}; street=address_keys(b for _,b,_ in candidates if b); lc_build={c for _,_,c in candidates if c}
        point_build=buildings.get(ident,set()); reasons=[]
        same_building=len(lc_build)==len(point_build)==1 and lc_build==point_build and bool(re.fullmatch(r'[A-Z][A-Z0-9]{3}',next(iter(lc_build))))
        bad_building=len(lc_build)>1 or len(point_build)>1 or bool(lc_build and point_build and lc_build!=point_build)
        different_address=bool(s[6] and street and address_key(s[6]) not in street)
        if len(postal)!=1: reasons.append('multiple_postal_zips')
        if len(street)>1: reasons.append('multiple_postal_streets')
        if len(lc_build)>1: reasons.append('multiple_postal_buildings')
        if len(point_build)>1: reasons.append('multiple_point_buildings')
        if lc_build and point_build and lc_build!=point_build: reasons.append('building_code_mismatch')
        if s[3] and s[3] not in postal: reasons.append('existing_zip_mismatch')
        if different_address and not same_building: reasons.append('address_mismatch_without_building_confirmation')
        if reasons:
            conflicts.append(ident);details[ident]=reasons;reason_counts.update(reasons)
            if bad_building or different_address:
                # Do not advertise an unconfirmed point tied to conflicting
                # campus evidence. Existing reported admissions ZIP is retained.
                t=list(s);t[7]=t[8]=None;records[ident]=tuple(t)
            continue
        if same_building: building_matches+=1
        else: unconfirmed+=1
        t=list(s)
        if not t[3]: t[3]=next(iter(postal));filled+=1
        if street and (not t[6] or different_address):
            if different_address:
                overrides.append(ident);reason_counts['lcgms_address_preferred_matching_building']+=1
                # An address replacement must not silently retain unrelated
                # directory coordinates. Only a unique matching source point
                # supports the replaced address. Never manufacture a point.
                xy={(a,b) for a,b,_,_ in positions.get(ident,set())}
                if t[7] is not None and (len(xy)!=1 or any(abs(t[7]-a)>0.001 or abs(t[8]-b)>0.001 for a,b in xy)):
                    t[7]=t[8]=None;reason_counts['point_withheld_after_address_preference']+=1
            else:addresses_filled+=1
            t[6]=sorted(b for _,b,_ in candidates if b)[0]
        records[ident]=tuple(t)
        reason_counts['accepted']+=1
    report.update(zip_filled=filled,address_filled=addresses_filled,missing_dbns=missing,conflicting_dbns=conflicts,building_matches=building_matches,building_unconfirmed=unconfirmed,postal_dbn_matches=matched,reason_counts=dict(reason_counts),rejected_reasons_by_dbn=details,lcgms_address_preferred_dbns=overrides,note='Exact DBN; LCGMS is postal source of record. A unique matching point building permits LCGMS address precedence, with disagreements logged. Conflicting buildings, ZIPs, or unconfirmed street mismatches withheld. Historical point vintage and campus identity require review; unconfirmed building matches are not campus verification.')
    return report
