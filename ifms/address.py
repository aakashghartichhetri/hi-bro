"""Conservative NYC street normalization for comparison, never geocoding.

LCGMS is the school postal source of record. These helpers only normalize
common spelling, street suffixes and recognizable locality suffixes; Queens
hyphenated house numbers and street numbers remain distinct.
"""
import re
import unicodedata

ALIASES = {
    'st':'street','str':'street','ave':'avenue','av':'avenue','rd':'road',
    'blvd':'boulevard','boul':'boulevard','dr':'drive','pl':'place','ct':'court',
    'ln':'lane','pkwy':'parkway','hwy':'highway','ter':'terrace','cir':'circle',
    'n':'north','s':'south','e':'east','w':'west',
}
# Locality text is stripped only after a comma/newline or an explicit NY/ZIP
# suffix. The street name, including its house number, is never fuzzy matched.
LOCALITY = re.compile(r'^(?:new york(?: city)?|nyc|manhattan|bronx|the bronx|brooklyn|queens|staten island|long island city|lic|astoria|flushing|jamaica|forest hills|elmhurst|east elmhurst|jackson heights|woodside|sunnyside|ridgewood|maspeth|fresh meadows|bayside|far rockaway|rockaway park|ozone park|south ozone park|richmond hill|south richmond hill|howard beach|woodhaven|kew gardens|bellerose|queens village|little neck|whitestone|college point|corona|hollis|rosedale|springfield gardens|cambria heights|saint albans|st albans|ny|n y|[0-9]{5}(?:-[0-9]{4})?)(?:\s|$)', re.I)

def address_key(value):
    if not value: return ''
    s=unicodedata.normalize('NFKC',str(value)).lower().replace('–','-').replace('—','-')
    s=re.sub(r'\s*\(?(?:united states(?: of america)?|usa|u\.s\.a\.)\)?\s*$', '', s)
    s=re.sub(r'\b(?:ny|n\.y\.|new york)\s+[0-9]{5}(?:-[0-9]{4})?\s*$', '', s).strip(' ,')
    s=re.sub(r'\b[0-9]{5}(?:-[0-9]{4})?\s*$', '', s).strip(' ,') if re.search(r'\b(?:street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|place|pl)\b',s) else s
    parts=[p.strip() for p in re.split(r'[,\n]+',s) if p.strip()]
    while len(parts)>1 and LOCALITY.match(parts[-1]): parts.pop()
    s=' '.join(parts).strip()
    # For non-comma addresses only remove recognized city tails following a
    # street suffix; do not treat arbitrary trailing text as a locality.
    s=re.sub(r'\b(street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|place|pl|court|ct|lane|ln|parkway|pkwy)\.?\s+(?:new york(?: city)?|manhattan|bronx|the bronx|brooklyn|queens|staten island|nyc|ny)\s*$',r'\1',s)
    s=re.sub(r'\b([0-9]+)(?:st|nd|rd|th)\b',r'\1',s)
    s=re.sub(r'(?<=\d)\s*-\s*(?=\d)','-',s)
    s=re.sub(r'[^a-z0-9\- ]',' ',s)
    words=s.split()
    # 'St' at the beginning of a street name may mean Saint, not Street.
    return ' '.join(ALIASES.get(w,w) if w!='st' or i==len(words)-1 else w for i,w in enumerate(words))


def address_keys(values):
    return {address_key(x) for x in values if address_key(x)}
