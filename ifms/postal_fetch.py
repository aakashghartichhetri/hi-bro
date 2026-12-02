"""Acquire the official LCGMS report via its public download page, not a guessed API.
If the page format changes, require an operator-provided workbook. No guessed ZIPs.
"""
import os,re
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from .school_postal import load

PAGE='https://www.nycenet.edu/PublicApps/LCGMS.aspx'
HOSTS={'www.nycenet.edu','nycenet.edu'}

def allowed(url):
    p=urlsplit(url)
    return p.scheme=='https' and p.hostname in HOSTS and not p.username and not p.password

class DownloadForm(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.forms=[];self.form=None;self.anchor=None;self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='form':
            self.form={'action':a.get('action',''),'method':a.get('method','get').lower(),'hidden':{},'buttons':[]};self.forms.append(self.form)
        if tag=='input' and self.form and a.get('name'):
            if a.get('type','').lower()=='hidden':self.form['hidden'][a['name']]=a.get('value','')
            if a.get('type','').lower()=='submit':self.form['buttons'].append(a)
        if tag=='a':self.anchor=[a.get('href',''),[],self.form]
    def handle_data(self,data):
        if self.anchor:self.anchor[1].append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor:self.links.append(self.anchor);self.anchor=None
        if tag=='form':self.form=None

def acquire(client,request):
    response=request(client,PAGE); base=str(response.url)
    if not allowed(base):raise ValueError('Unexpected LCGMS page redirect')
    parser=DownloadForm();parser.feed(response.text)
    candidates=[(href,form) for href,text,form in parser.links if 'downloadable school data' in ' '.join(text).lower()]
    if len(candidates)==1:
        href,form=candidates[0]
        match=re.fullmatch(r"javascript:\s*__doPostBack\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]*)['\"]\s*\)\s*;?",href,re.I)
        if match and form and form['method']=='post':
            target=urljoin(base,form['action']);payload={**form['hidden'],'__EVENTTARGET':match[1],'__EVENTARGUMENT':match[2]}
            if not allowed(target):raise ValueError('Unexpected LCGMS form host')
            result=client.post(target,data=payload,follow_redirects=False);result.raise_for_status()
        elif not href.lower().startswith('javascript:') and href:
            target=urljoin(base,href)
            if not allowed(target):raise ValueError('Unexpected LCGMS download host')
            result=client.get(target,follow_redirects=False);result.raise_for_status()
        else:raise ValueError('LCGMS download control is not recognized')
    else:
        buttons=[(f,b) for f in parser.forms for b in f['buttons'] if 'downloadable school data' in b.get('value','').lower()]
        if len(buttons)!=1 or buttons[0][0]['method']!='post':raise ValueError('LCGMS download control is not recognized')
        form,b=buttons[0];target=urljoin(base,form['action'])
        if not allowed(target):raise ValueError('Unexpected LCGMS form host')
        result=client.post(target,data={**form['hidden'],b['name']:b['value']},follow_redirects=False);result.raise_for_status()
    if len(result.content)>100_000_000:raise ValueError('LCGMS report too large')
    return result.content

def resolve(client,request,data):
    explicit=os.getenv('IFMS_SCHOOL_LOCATIONS_FILE')
    if explicit:return Path(explicit),True
    # Portable persistent override. No silent replacement of an operator file.
    paths=[data/'source-data'/('lcgms'+ext) for ext in ('.xlsx','.csv')]
    present=[p for p in paths if p.is_file()]
    if len(present)>1:raise ValueError('Keep just one LCGMS input: lcgms.xlsx or lcgms.csv')
    if present:return present[0],True
    bundled=os.getenv('IFMS_BUNDLED_POSTAL_FILE')
    if bundled:return Path(bundled),True
    try:
        raw=acquire(client,request)
        import tempfile
        # Temporary file only, not an implicit cached override of future refreshes.
        fd,name=tempfile.mkstemp(suffix='.xlsx' if raw[:2]==b'PK' else '.csv',prefix='ifms-lcgms-')
        p=Path(name)
        try:
            with os.fdopen(fd,'wb') as f:f.write(raw)
            load(p)
        except BaseException:
            p.unlink(missing_ok=True);raise
        return p,False
    except Exception as exc:
        raise ValueError(f'Automatic LCGMS download failed: {exc}. Download the official report at {PAGE}, save genuine XLSX or UTF-8 CSV (the original HTML export also works) to {paths[0]} (or lcgms.csv), then retry preflight.') from exc
