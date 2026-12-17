"""Portable entry point for one reference-study topology. No live device I/O."""
from pathlib import Path
import argparse, csv, json, os, re, sys
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import package
from package import must

def get(name):
    return json.loads(package.content(ROOT,name))

def find(query):
    text=query.strip().casefold()
    if not text:
        return []
    cards=get('data/cards.json')
    if re.fullmatch(r'usb\d{2}',text):
        return [c for c in cards if c['id'].casefold()==text]
    def accept(c):
        raw=' '.join(c[k] for k in ('id','chapter','title','tags','evidence','action')).casefold()
        return all(t in raw for t in text.split())
    return [c for c in cards if accept(c)]

def review():
    manifest=package.validate()
    data=lambda n: get('output/'+n+'.json')
    flow,station,audit,mechanical=[data(k) for k in ('flow','station','audit','mechanical')]
    order=['evidence','windows' if flow['windows'] else 'local','native','connectivity',
           'power_and_si','assembly','counterexamples','review']
    must([s['step'] for s in flow['steps']]==order and all(s['accepted'] for s in flow['steps'])
         and flow['status']=='STUDY_COMPLETE_ONLY' and not flow['release'],'flow receipt')
    must(station['remote_windows']==flow['windows'] and station['matched_before_fill']==23
         and len(station['outputs'])==23 and station['peer_ephemeral_cleanup'],'station receipt')
    for k,d in station['inputs'].items():
        must(package.digest(package.content(ROOT,k))==d,'drawing input changed '+k)
    for k,d in audit['files'].items():
        must(package.digest(package.content(ROOT,'output/'+k))==d,'readback changed '+k)
    must(mechanical['assembly_sha256']==package.digest(package.content(ROOT,'output/USB5806_Lab.step'))
         and mechanical['all_valid'] and not mechanical['release'],'STEP evidence')
    must(not any(audit['native'][k] for k in ['erc','drc','unrouted','parity','exclusions','ignored_drc_rules']),'rules')
    must(len(audit['channels'])==21 and audit['native']['nets']==99,'channels')
    must(not data('bench')['electrically_tested'] and not data('electrical')['engineering_release'],'release flags')
    must(data('negative')['rejected']==35 and data('native-controls')['source_unchanged'],'counterexamples')
    with (ROOT/'output/bench-template.csv').open(encoding='utf-8-sig',newline='') as f:
        must([r['状态'] for r in csv.DictReader(f)]==['未测']*19,'measurement template')
    cards=get('data/cards.json')
    must([c['id'] for c in cards]==[f'USB{i:02}' for i in range(1,51)], 'card ids')
    for c in cards:
        must(c['scope']=='reference-study' and c['refs'],'unreferenced card')
        for r in c['refs']:
            target=urlsplit(r['url'])
            if r['kind']=='lab':
                must(target.path in package.FILES and target.path==r['url'],'unpackaged link '+r['url'])
            else:
                must(target.scheme=='https' and target.hostname and not target.username and not target.password,'external link')
    js=package.content(ROOT,'viewer/evidence.js').decode('utf8')
    display=json.loads(js.removeprefix('const HUB = ').removesuffix(';\n'))
    must(display['cards']==cards and display['channels']==audit['channels'],'viewer data')
    gaps=data('exposure')['reviews']
    must(len(gaps)==len(display['gaps'])==74 and all(row['status']=='REVIEW' for row in gaps),'pending reviews')
    for row,entry in zip(gaps,display['gaps']):
        must(all(row[k]==entry[k] for k in ['layer','pair','other','near_mm','parallel_mm','gap_mm']),'projection data')
    return dict(check='stored evidence only', manifest=manifest, platform=station['peer']['system'],
                nets=audit['native']['nets'],pairs=len(audit['channels']),cards=len(cards),
                spacing_reviews=len(gaps),unmeasured=19,status=flow['status'],production_release=False)

def main():
    p=argparse.ArgumentParser(description='USB5806/KD 六层参考练习，不操作硬件')
    s=p.add_subparsers(dest='command',required=True)
    s.add_parser('plan',help='列出固定拓扑、决策与顺序')
    s.add_parser('check',help='离线检查交付清单、引用和已有证据')
    search=s.add_parser('find',help='按卡号或空格分隔的关键词查 50 张来源卡')
    search.add_argument('query')
    replay=s.add_parser('replay',help='用 LangGraph 运行固定练习，需要完整环境')
    replay.add_argument('dest', type=Path)
    replay.add_argument('--windows', action='store_true', help='仅使用已有 SSH 共享连接重绘')
    args=p.parse_args()
    if args.command=='replay':
        cmd=[sys.executable,'-IB',str(ROOT/'flow.py'),str(args.dest.resolve())]
        if args.windows:
            cmd.append('--windows')
        os.execv(cmd[0],cmd)
    if args.command=='plan':
        print('USB5806/KD，固定一上六下。外部三路电源，六层，128 × 130 mm。')
        print('资料核对 → 本地或 Windows 重绘 → KiCad → 连接与间距 → 电源与阻抗 → 装配 → 反例 → 复审')
        print('任一阶段失败即停止。远端模式失败不改走本地。全部通过时只完成研究，不放行投产。')
    elif args.command=='check':
        print(json.dumps(review(),indent=2,ensure_ascii=False))
    else:
        cards=find(args.query)
        if not cards:
            sys.exit('没有找到同时包含这些词的卡片。可用单个术语或 USB01 至 USB50。')
        print(json.dumps(cards,indent=2,ensure_ascii=False))

if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError,KeyError) as exc:
        sys.exit('未通过检查 · '+str(exc))
