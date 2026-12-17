"""Cross-check independent fixed lead schedule against KiCad's exported netlist."""
import json,csv,xml.etree.ElementTree as ET,subprocess,sys
from pathlib import Path
import yaml
FEEDS={'J8':('5V supply',['PORT5V']*3+['GND']*3,['RD']*3+['BK']*3),
       'J9':('Logic supply',['VDD12','VDD12','VDD33','GND','GND','GND'],['BU','BU','OG','BK','BK','BK'])}

def generate(folder):
    root=ET.parse(folder/'netlist.xml')
    actual={(n.get('ref'),int(n.get('pin'))):net.get('name') for net in root.findall('./nets/net') for n in net.findall('node')}
    names={}
    cables={}
    ties=[]
    rows=[]
    for i,(ref,(desc,rails,colors)) in enumerate(FEEDS.items(),1):
        feed='PSU'+str(i)
        harness='W'+str(i)
        if any(actual.get((ref,p))!=name for p,name in enumerate(rails,1)):
            raise ValueError('fixed harness does not match schematic '+ref)
        names[feed]=dict(type=desc,subtype='regulated bench leads',pinlabels=rails,notes='Logical wire numbers only')
        names[ref]=dict(type='6P-SCN',subtype='soldered',manufacturer='JST',mpn='6P-SCN',pinlabels=rails,
                        notes='SCN-001T-1.0K crimp x 6')
        cables[harness]=dict(gauge='22 AWG',category='bundle',colors=colors,wirecount=6,show_wirenumbers=True,
                             notes='Mark both ends. Cut length TBD.')
        ties.append([{n:[1,2,3,4,5,6]} for n in (feed,harness,ref)])
        rows.extend([[ref,j,harness+'-'+str(j),rails[j-1],colors[j-1],'22','SCN-001T-1.0K','TBD'] for j in range(1,7)])
    with (folder/'leads.csv').open('w',encoding='utf-8',newline='') as f:
        csv.writer(f,lineterminator='\n').writerows([['PCB','Pin','Marker','Net','Trial color','AWG','Crimp','Length mm']]+rows)
    yml=folder/'harness.yml'
    yml.write_text(yaml.safe_dump(dict(connectors=names,cables=cables,connections=ties),sort_keys=False),encoding='utf-8')
    subprocess.run([str(Path(sys.executable).with_name('wireviz')),'-f','sp',str(yml)],check=True)
    # WireViz identifiers allow a pin-by-pin SVG integrity test independent of color.
    svg=ET.parse(folder/'harness.svg')
    edges=[v for v in svg.iter() if v.get('class')=='edge']
    texts=[v.text for v in svg.iter() if v.tag.endswith('}text')]
    if len(edges)!=24 or not all(key in texts for key in ('J8','J9','W1','W2')): raise ValueError('harness rendering incomplete')
    print(len(edges),'terminations and 12 mappings checked')
if __name__=='__main__':generate(Path(sys.argv[1]))
