"""Destructive negative controls on deep copies only. The checked KiCad project stays untouched."""
from pathlib import Path
from copy import deepcopy
import sys
from audit import design_checks,channel_checks,padmap,load,save,require,planes,si_geometry,guard_geometry,check_escape

from screen import verify_connectors, contacts

def pad(m,ref,n):
    return next(x for x in m['pads'] if x['ref']==ref and x['n']==str(n))
def swap(m,ref,n,k):
    a,b=pad(m,ref,n),pad(m,ref,k)
    a['net'],b['net']=b['net'],a['net']
def trim(m):
    t=next(x for x in m['tracks'] if x['net']=='UP_TX_IC_P')
    m['tracks'].remove(t)
def stub(m):
    t=deepcopy(next(x for x in m['tracks'] if x['net']=='P5_D_N'))
    t['b']=[t['a'][0],t['a'][1]+3]
    t['length']=3.0
    m['tracks'].append(t)
def wrong_zone(m):
    next(z for z in m['zones'] if z['net']=='VDD33')['net']='PORT5V'
def via(m):
    v=next(v for v in m['vias'] if v['net']=='GND')
    v['net']='UP_RX_N'
def no_ground(m):
    # Fixture reproduces the original QFN pin 27 via clipping the P3 D+ launch.
    from shapely.geometry import Point
    copper=planes(m)
    key=('In1.Cu','GND')
    copper[key]=copper[key].difference(Point(141.6,109.03).buffer(.405))
    guard_geometry(si_geometry(m,channel_checks(m),copper))

def block_exit(m):
    m['tracks'].append(dict(net='PRT_CTL2',layer='F.Cu',w=.15,a=[152.6,103.9],b=[152.6,104.8]))

def run(folder):
    m=load(folder/'measured.json')
    design_checks(m);channel_checks(m);planes(m)
    outcomes=[]
    def fail(name,check,damage,match):
        copy={**m}
        for k in ('components','tracks','pads','vias'): copy[k]=deepcopy(m[k])
        copy['zones']=[dict(z) for z in m['zones']]
        damage(copy)
        try:check(copy)
        except ValueError as e:
            require(match in str(e),name+' unexpected stop '+str(e))
            outcomes.append(dict(test=name,stopped_by=str(e)))
        else: raise ValueError('false accept '+name)
    def wire(name,ref,n,net,msg):
        fail(name,design_checks,lambda d:pad(d,ref,n).update(net=net),msg)
    wire('drop-83','U1',83,'NC','supply pin 83')
    wire('remove-ep','U1',101,'NC','EP')
    wire('test-high','U1',23,'VDD33','U1.23')
    wire('host-backfeed','R11',1,'PORT5V','R11')
    wire('switch-cross','U5',4,'PRT_CTL1','port control')
    fail('short-shell',design_checks,lambda d:[p.update(net='GND') for p in d['pads'] if p['ref']=='J7' and p['n']=='10'],'shield')
    wire('strap-up','R2',2,'VDD33','R2')
    wire('force-xtalo','U1',4,'REF25','isolated')
    wire('io-cable-cross','J9',3,'VDD12','J9')
    fail('drop-bypass',design_checks,lambda d:d['components']['C16'].update(value='1n'),'decoupling')
    fail('incorrect-QFN',design_checks,lambda d:pad(d,'U1',100).update(at=[143,94]),'QFN pitch')
    fail('thermal-array',design_checks,lambda d:next(v for v in d['vias'] if v['drill']==.33).update(drill=.2),'thermal')
    fail('incorrect-ILIM',design_checks,lambda d:d['components']['R21'].update(value='124R'),'ILIM')
    fail('D-plus-minus',channel_checks,lambda d:swap(d,'J3',2,3),'polarity')
    fail('unexpected-SS-map',channel_checks,lambda d:swap(d,'J1',5,6),'polarity')
    fail('TX-to-RX',channel_checks,lambda d:swap(d,'J4',6,9),'polarity')
    fail('DC-block-value',channel_checks,lambda d:d['components']['C101'].update(value='100p'),'series')
    fail('open-trace',channel_checks,trim,'UP_TX_P')
    fail('branch-stub',channel_checks,stub,'P5_D_N')
    fail('extra-via',channel_checks,via,'UP_RX_N')
    fail('lost-island',planes,wrong_zone,'reference layers')
    fail('pin27-antipad',no_ground,lambda m:None,'ground void')
    fail('closed-escape',check_escape,block_exit,'PRT_CTL3')
    for test,ref,value,reason in [
        ('switch-active-low','U7','TPS2552DBVR','switch polarity'),
        ('high-reset-threshold','U8','TPS3808G33DBVR','reset SKU'),
        ('reset-pull-small','R10','1k 1%','reset pullup'),
        ('host-large-load','C20','47u','upstream capacitance'),
        ('attach-wrong-pull','R6','200k 1%','mode strapping'),
        ('bulk-error','C55','10u','bulk capacitance'),
        ('wrong-XO','Y1','24 MHz','oscillator grade'),
        ('shield-magnitude','R31','330k','shield values')]:
        fail(test,design_checks,lambda d:d['components'][ref].update(value=value),reason)
    fail('reflected-B',verify_connectors,lambda d:pad(d,'J1',1).update(at=pad(d,'J1',2)['at']),'mirror or hole shift')
    fail('round-shell-slot',verify_connectors,lambda d:pad(d,'J3',10).update(drill=[.60,.60]),'slot')
    fail('reverse-feed',verify_connectors,lambda d:pad(d,'J9',1).update(at=pad(d,'J9',6)['at']),'rotation')
    fail('wicking',contacts,lambda d:next(x for x in d['vias'] if x['drill']!=.33).update(at=pad(d,'D3',1)['at']),'via in SMT land')
    save(folder/'negative.json',dict(rejected=len(outcomes),outcomes=outcomes,
         scope=f'{len(outcomes)-2} mutations of KiCad readback and 2 geometric failure fixtures, kept out of the live project.'))
    print(len(outcomes),'negative controls rejected')
if __name__=='__main__':run(Path(sys.argv[1]))
