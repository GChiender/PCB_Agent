"""Offline design-review fixtures. Only consumes dictionaries. No USB, PSU, or instrument I/O."""
import csv, json, sys
from pathlib import Path
from common import jsonout

def triage(o):
    # Conservative policy for this board. Do not generalize these targets to all USB designs.
    if o['v12_V']<1.08 or o['v12_V']>1.32 or not 3.135<=o['v33_V']<=3.465:
        return 'rail_out_of_window'
    if o['v12_delay_us']>0 or o['vdet_early']:
        return 'supply_order'
    if max(o['t12_us'],o['t33_us'])>400 or min(o['t12_us'],o['t33_us'])<=0:
        return 'rise_time'
    if o['reset_hold_us']<5 or o['release_before_good']:
        return 'reset'
    if not o['clk_ready'] or abs(o['ppm'])>50 or o['jitter_ps']>=100 or not 40<=o['duty']<=60:
        return 'reference_clock'
    if o['strap_hold_us']<1000: return 'strap_window'
    if o['config2'] and o['smb_pulls'] and not o['host_attach']:
        return 'check_soc_cfg'
    if o['custom_image']:return 'review_descriptor_overrides'
    if not o['vbus_present']: return 'await_host'
    if o['pid_hs']!='2806' or o['ss_path'] and o['pid_ss'] not in ('5806',None):
        return 'check_port_disable_or_pid_override'
    if o['ss_path'] and o['pid_ss'] is None: return 'inspect_superspeed'
    if o['pid_hfc']!='2840': return 'check_hfc'
    if not o['ss_path']: return 'usb2_only_fixture'
    if set(o['observed'])!=set(range(1,7)) or len(o['observed'])!=6: return 'isolate_socket_path'
    return 'continue_to_electrical_lab'

def fault(pulses):
    """Simplified, already sampled low windows on PRT_CTL, measured in ms from port enable."""
    previous=None
    for start,end in pulses:
        if not 0<=start<end or (previous is not None and start<=previous):
            raise ValueError('expect non-overlapping pulse groups')
        if end<=10:continue
        start=max(start,10)
        if end-start>=5: return 'continuous_low'
        if previous is not None and start-previous<20: return 'double_pulse'
        previous=end
    return 'no_event_in_model'

def run(out):
    nominal=dict(v12_V=1.20,v33_V=3.30,v12_delay_us=-120,t12_us=170,t33_us=220,vdet_early=False,
        reset_hold_us=12000,release_before_good=False,clk_ready=True,ppm=25,jitter_ps=50,duty=50,strap_hold_us=2000,
        config2=False,smb_pulls=False,host_attach=False,custom_image=False,vbus_present=True,pid_hs='2806',
        pid_ss='5806',ss_path=True,pid_hfc='2840',observed=[1,2,3,4,5,6])
    trials=[('continue_to_electrical_lab',{}),('rail_out_of_window',dict(v12_V=1.40)),
        ('rail_out_of_window',dict(v33_V=3.09)),('supply_order',dict(v12_delay_us=200)),
        ('supply_order',dict(vdet_early=True)),('rise_time',dict(t12_us=450)),('reset',dict(reset_hold_us=3)),
        ('reference_clock',dict(clk_ready=False)),('reference_clock',dict(jitter_ps=102)),
        ('reference_clock',dict(ppm=81)),('strap_window',dict(strap_hold_us=900)),
        ('check_soc_cfg',dict(config2=True,smb_pulls=True)),('await_host',dict(vbus_present=False)),
        ('inspect_superspeed',dict(pid_ss=None)),('usb2_only_fixture',dict(ss_path=False,pid_ss=None)),
        ('check_port_disable_or_pid_override',dict(pid_hs='2805',pid_ss='5805')),
        ('review_descriptor_overrides',dict(custom_image=True,pid_hs='2805')),
        ('check_hfc',dict(pid_hfc=None)),('isolate_socket_path',dict(observed=[1,2,3,4,6]))]
    checks=[]
    for expected,change in trials:
        got=triage({**nominal,**change})
        if got!=expected:raise ValueError('triage '+expected)
        checks.append(dict(change=change,result=got))
    signals=[]
    for expected,seq in [('no_event_in_model',[(2,8)]),('continuous_low',[(22,28)]),('continuous_low',[(2,17)]),
                         ('no_event_in_model',[(23,24)]),('double_pulse',[(22,23),(34,35)]),
                         ('no_event_in_model',[(22,23),(46,47)])]:
        if fault(seq)!=expected:raise ValueError('fault model')
        signals.append(dict(prt_low_ms=seq,result=expected))
    jsonout(out/'bench.json',dict(scope='All inputs synthetic. Script has no hardware access.',baseline=nominal,
        triage=checks,overcurrent=signals,timers_ms=dict(start_lockout=10,minimum_low=5,rolling_window=20),
        note='Approximate sampled input model, gaps measured from trailing to leading edge. The switch fault filter and the hub sampling clock are not modeled. Check boundary cases on actual silicon.',
        electrically_tested=False,release=False))
    items=[
        ('A1','来料确认','料号后缀、顶标步进、封装方向、配置来源及对应勘误','照片与批次记录'),
        ('A2','装配','板厚及 J1 固定脚、A 口焊尾、J8/J9 线号、X 光检查 EP、实测孔槽','装配图、工艺记录与 X 光片'),
        ('A3','断电核对','各电源对地和相互间阻值、J1 VBUS 隔离、端口线序、外壳 RC','阻值矩阵与线束导通表'),
        ('B1','供电','独立限流台架和保护措施经工程师确认后才上电，确认负载端轨压、过冲和掉电顺序','J8/J9 及 U1 处波形'),
        ('B2','时序','VDD12 不晚于 VDD33，检查两路 10% 至 90%、RESET_N、VBUS_DET 和配置保持','同步波形与测量条件'),
        ('B3','时钟','释放前 25 MHz 稳定，核实占空比、输入幅度、抖动、探头负载','时域波形、频谱与带宽'),
        ('B4','上行先接','比较先接主机、先上电、拔线及慢斜坡，检查未供电输入、漏电和再枚举','电流、VBUS_DET 波形与日志'),
        ('C1','拓扑','分别接已验证的 HS 和 SS 主机，按实际镜像比对 USB2、USB3、HFC PID','描述符和拓扑树'),
        *[(f'C{i+1}',f'P{i} / J{i+1}',f'逐口核实两代速率、设备传输、PRT_CTL{i}、故障隔离和相邻端口状态','每口日志、电压波形及测试负载') for i in range(1,7)],
        ('D1','总负载','受控逐级负载，测量各接点电流、口端电压、纹波、温升及断开一根并线的风险','电子负载和热像记录'),
        ('D2','过流','由实验室用受控故障模拟器验证开关限流、消抖、Hub 报告和恢复，避免直接短路','开关、PRT_CTL 与主机时间关联'),
        ('D3','互操作','休眠、唤醒、反复插拔、连接器公差、不同线材与设备并发','设备和线材矩阵'),
        ('D4','高速及 EMC','板厂阻抗条、TDR、损耗、眼图、USB 测试夹具、ESD 和辐射','合规实验室报告'),
        ('E1','签核','记录工程师意见、BOM 冻结、DFM、变更跟踪和首板复验编号','独立审核签名与版本摘要')]
    with (out/'bench-template.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,lineterminator='\n').writerows([['序号','对象','核查内容','期望证据','样机编号','仪器与日期','测量结果','附件','审核人','状态'],
                                               *[[*q,'','','','','','未测'] for q in items]])
    print(len(checks),len(signals),len(items))
if __name__=='__main__':run(Path(sys.argv[1]))
