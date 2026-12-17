"""Read pinned device tables from local originals. Never fetch or execute remote code."""
import csv, hashlib, re, subprocess, sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = Path.home()/'.local/state/pcb-agent/usb5806'
def table(pdf):
    page = subprocess.check_output(['/usr/bin/pdftotext','-f','9','-l','9','-layout',pdf,'-'],text=True)
    rows = {}
    for line in page.splitlines():
        m = re.fullmatch(r"\s*(\d+)\s+(\S+)\s+(\S+)\s+(\d+)\s+(\S+)\s+(\S+)\s*",line)
        if m:
            for i in (1,4):
                n = int(m[i])
                assert n not in rows, n
                rows[n]=(m[i+1],m[i+2])
    if sorted(rows)!=list(range(1,101)):
        raise ValueError("incomplete PIN SYMBOLS table")
    return rows

def ports(pdf,pins):
    """Find X columns in Table 277. Keep the physical and logical fields independent."""
    data={}
    for n in (152,153):
        page=subprocess.check_output(['/usr/bin/pdftotext','-f',str(n),'-l',str(n),'-layout',pdf,'-'],text=True)
        section=page.split('TABLE 277:',1)[1].split('TABLE 278:',1)[0]
        head=next(x for x in section.splitlines() if 'datasheet)' in x)
        cols=[(m.start(),int(m[0])) for m in re.finditer(r'\d',head)]
        if [i for _,i in cols]!=list(range(8))*2:raise ValueError('column header changed')
        for line in section.splitlines():
            m=re.match(r'\s*(\d+)\s+(USB[23]\S+)',line)
            if not m: continue
            pin=int(m[1])
            marks=[i.start() for i in re.finditer(r'\bX\b',line)]
            if len(marks)!=2:raise ValueError('port markers')
            mapped=[]
            for i,pos in enumerate(marks):
                delta,value=min((abs(x-pos),c) for x,c in cols[i*8:i*8+8])
                if delta>1:raise ValueError('column alignment')
                mapped.append(value)
            if pin in data or pins[pin][0].split('/')[0]!=m[2]:raise ValueError('different name '+str(pin))
            expected=0 if 'UP' in m[2] else int(m[2][-1])
            if mapped!=[expected,expected]:raise ValueError('check device remapping '+str(pin))
            data[pin]=(m[2],*mapped,n)
    if len(data)!=42: raise ValueError('port table incomplete')
    return data

def lecture_catalog(raw):
    loc=raw/'lessons'
    urls=(loc/'sources.txt').read_text().strip().splitlines()
    def details(f):
        p=loc/f
        return dict(bytes=p.stat().st_size,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
    info={
        'router':dict(title='Interactive routing algorithms in modern PCB design tools',
           event='FOSDEM 2015',speaker='Tomasz Włostowski',url=urls[0],slide_id='route2015',
           page='https://archive.fosdem.org/2015/schedule/event/pcb_routing/',
           duration_s_approx=1081,resolution=[1280,720],fps=25,
           reviewed_frames_s=sorted(set([*range(0,1001,100),*range(685,814,16),*range(820,1055,18)])),
           method='选取讲者演示的画面，另查讲义，未听录音。',**details('router.mp4')),
        'wire':dict(title='WireViz - Beautiful wiring documentation',
           event='FOSDEM 2025',speaker='Daniel Rojas',url=urls[1],slide_id='wire2025',
           page='https://archive.fosdem.org/2025/schedule/event/fosdem-2025-4612-wireviz-beautiful-wiring-documentation/',
           subtitle=dict(url=urls[1].replace('.av1.webm','.vtt'),**details('wire.vtt')),
           duration_s_approx=957.4,resolution=[1920,1080],fps=30,
           reviewed_frames_s=sorted(set([*range(0,901,100),304,330,356,420,450,480])),
           method='选取画面并核对 05:05–05:28 附近的字幕和配套讲义，未听录音。',**details('wire.webm'))}
    for key,t in info.items():
        if not t['url'].startswith('https://video.fosdem.org/') or t['reviewed_frames_s'][-1]>=t['duration_s_approx']: raise ValueError(key)
    (ROOT/'data/videos.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n')

def collect(raw):
    source = {}
    for slug in 'hub ds dsc err errc checkc evb evba guide layout typea wu scn switch tvs reset trigger xo route2015 wire2025 options wurev'.split():
        path = raw/'pdf'/(slug+'.pdf')
        source[slug]=dict(url=(raw/'log'/(path.name+'.url')).read_text().strip(),
                          sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                          bytes=path.stat().st_size, pages=int(re.search(r'(?m)^Pages:\s+(\d+)',
                              subprocess.check_output(['/usr/bin/pdfinfo',path],text=True))[1]))
    source['wurev']['manufacturer_url']='https://www.we-online.com/components/products/datasheet/692221030100.pdf'
    a,b=[table(raw/'pdf'/(slug+'.pdf')) for slug in ('hub','dsc')]
    if a!=b: raise ValueError("pin or reset column changed between variants")
    legacy=table(raw/'pdf/ds.pdf')
    changes={i:dict(old=legacy[i][0],current=a[i][0]) for i in a if legacy[i]!=a[i]}
    if set(changes)!={21,22,24} or not all(legacy[i][1]==a[i][1] and legacy[i][0].split('/')[0]==a[i][0].split('/')[0] for i in a):
        raise ValueError('review historical pin table changes')
    (ROOT/'data/variants.json').write_text(json.dumps(dict(table_page=9,
        DS00002236E_vs_DS00003173D=dict(pin_name_matches=100,reset_matches=100),
        DS00002236C_vs_DS00002236E=dict(primary_matches=100,reset_matches=100,changed_aliases=changes,
        revision_history_page=57)),indent=2)+'\n')
    lecture_catalog(raw)
    portmap=ports(raw/'pdf'/'options.pdf',a)
    with (ROOT/'data'/'portmap.csv').open('w',newline='') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(('pin','function','logical','physical','an2316_page'))
        out.writerows((i,*portmap[i]) for i in sorted(portmap))
    with (ROOT/'data'/'pins.csv').open('w',newline='') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(('pin','name','reset'))
        out.writerows((i,*a[i]) for i in range(1,101))
    (ROOT/'data'/'sources.json').write_text(json.dumps(source,ensure_ascii=False,indent=2)+'\n')
    print(len(a),'pin symbols + reset states match',len(source),'sources')
if __name__=='__main__': collect(Path(sys.argv[1]) if len(sys.argv)>1 else RAW)
