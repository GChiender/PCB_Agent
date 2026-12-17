#!/usr/bin/env python3
"""Portable data-only exchange of a small single-sheet BoardAgent project."""

import argparse
import hashlib
import io
import json
import platform
import re
import stat
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

LIMIT = 32 * 1024 * 1024
INPUTS = {'TASK.md', 'design.json'}
REPORTS = {'erc.json', 'drc.json', 'netlist.xml'}
META = 'manifest.json'


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), 'JSON 字段重名')
    return d


def parse(data):
    return json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique)


def project_files(name):
    require(
        isinstance(name, str)
        and re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,31}', name)
        and not re.fullmatch('con|prn|aux|nul|com[1-9]|lpt[1-9]', name, re.I),
        '不支持的工程名称',
    )
    return {name + '.kicad_' + ext for ext in ('sch', 'pcb', 'pro')} | {
        'sym-lib-table',
        'fp-lib-table',
        'BoardAgent.kicad_sym',
    }


def read(path):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        '只接受普通文件 ' + path.name,
    )
    require(0 < info.st_size <= LIMIT, '文件为空或过大 ' + path.name)
    with path.open('rb') as f:
        data = f.read(LIMIT + 1)
    require(len(data) == info.st_size, '读取时文件发生变化')
    return data


def index(files):
    return {name: {'bytes': len(data), 'sha256': sha(data)} for name, data in files.items()}


def write_bundle(path, meta, files):
    content = {
        **files,
        META: json.dumps(dict(meta, files=index(files)), indent=2, ensure_ascii=False).encode(),
    }
    require(sum(map(len, content.values())) <= LIMIT, '交接内容超过 32 MiB')
    raw = io.BytesIO()
    with ZipFile(raw, 'w', ZIP_DEFLATED) as packet:
        for name in sorted(content):
            packet.writestr(name, content[name])
    require(raw.tell() <= LIMIT, '交接包超过 32 MiB')
    with path.open('xb') as f:
        f.write(raw.getvalue())
    return sha(raw.getvalue())


def bundle(path, kind, digest=None):
    data = read(path)
    if digest is not None:
        require(sha(data) == digest.lower(), '包 SHA-256 不匹配')
    with ZipFile(io.BytesIO(data)) as packet:
        names = packet.namelist()
        require(len(set(names)) == len(names) and META in names, '包内项目重复或缺少清单')
        require(sum(i.file_size for i in packet.infolist()) <= LIMIT and len(names) <= 16, '包超限')
        for item in packet.infolist():
            require(
                item.filename == item.orig_filename
                and not item.is_dir()
                and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                '包内含非常规文件',
            )
        m = parse(packet.read(META))
        require(
            m['version'] == 1
            and m['kind'] == kind
            and m['mode'] in ('rehearsal', 'design')
            and re.fullmatch('[0-9a-f]{32}', m['task_id']),
            '无效交接信息',
        )
        allowed = project_files(m['name']) | (INPUTS if kind == 'task' else REPORTS)
        require(set(names) == allowed | {META}, '包内有多余、缺失或不安全的文件名')
        # Never use extractall or take a path directly from a manifest.
        files = {name: packet.read(name) for name in allowed}
        require(index(files) == m['files'], '文件摘要或大小不符')
    return m, files, sha(data)


def pack(args):
    design = read(args.source / 'design.json')
    name = parse(design)['name']
    files = {key: read(args.source / key) for key in project_files(name)}
    task_id = uuid.uuid4().hex
    if args.brief:
        brief = read(args.brief).decode('utf-8-sig')
        mode, title = 'design', '设计任务'
    else:
        brief = '只演练接收、核查与回传。保留原设计，无需修改功能。'
        mode, title = 'rehearsal', '流程演练，不是新板设计'
    text = f"""# PCB Agent · {title}

任务编号 `{task_id}`

{brief}

## 接手范围

请在本目录的工作副本中使用本机 KiCad 9 或 10 打开 `{name}.kicad_pro`。保留原包。
检查原理图和 PCB、位号、供电极性、走线和板框，保存并关闭编辑器。
`design.json` 是本次引脚约定。若要改变连接、器件范围或电路功能，先请发起方更新任务。
若版本不兼容或缺库，请记录具体错误，勿覆盖旧工程或隐藏违规。
请向发起方说明实际改动和未验证项。没有打开界面时明确写明。
按独立可信的交接工具说明运行 finish，将工作副本和原生检查结果交回。
不修改原包，不执行包内脚本，不自动发布、下单、上电或读取其他工程。
"""
    meta = dict(version=1, kind='task', name=name, mode=mode, task_id=task_id)
    files['TASK.md'], files['design.json'] = text.encode(), design
    return dict(meta, sha256=write_bundle(args.task, meta, files))


def receive(args):
    task, files, ref = bundle(args.task, 'task', args.sha256)
    args.work.mkdir()
    for name, data in files.items():
        with (args.work / name).open('xb') as f:
            f.write(data)
    return dict(task_id=task['task_id'], mode=task['mode'], task_sha256=ref)


def reports(cli, name, files):
    # Snapshot only approved project files. Unrelated work files never reach KiCad.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for key, data in files.items():
            (root / key).write_bytes(data)

        def run(*argv):
            return subprocess.run(
                [cli, *argv], cwd=root, check=True, timeout=120, stdout=subprocess.PIPE
            ).stdout

        version = run('version').decode().strip()
        require(re.match(r'^(9|10)\.', version), '需 KiCad 9 或 10')
        run('sch', 'erc', '--format', 'json', '-o', 'erc.json', name + '.kicad_sch')
        run(
            'pcb',
            'drc',
            '--schematic-parity',
            '--all-track-errors',
            '--format',
            'json',
            '-o',
            'drc.json',
            name + '.kicad_pcb',
        )
        run(
            'sch',
            'export',
            'netlist',
            '--format',
            'kicadxml',
            '-o',
            'netlist.xml',
            name + '.kicad_sch',
        )
        out = {key: read(root / key) for key in REPORTS}
        # Strip absolute export paths, which can include a Windows account name.
        doc = ET.fromstring(out['netlist.xml'])
        for node in doc.findall('./design/source') + doc.findall('./libraries/library/uri'):
            node.text = PureWindowsPath(node.text).name
        out['netlist.xml'] = ET.tostring(doc, encoding='utf-8', xml_declaration=True)
    return version, out


def assess(task, inputs, reply, files, ref):
    require(
        all(task[k] == reply[k] for k in ('task_id', 'mode', 'name'))
        and reply['task_sha256'] == ref,
        '回包与发出的任务不符',
    )
    name = task['name']
    erc, drc = [parse(files[key]) for key in ('erc.json', 'drc.json')]
    for report, suffix in ((erc, 'sch'), (drc, 'pcb')):
        require(
            report['source'] == name + '.kicad_' + suffix
            and report['kicad_version'] == reply['kicad']
            and {'error', 'warning'} <= set(report['included_severities']),
            '报告来源或筛选不符',
        )
    require(erc['sheets'], '缺少原理图规则检查页')
    e = [v for sheet in erc['sheets'] for v in sheet['violations']]
    issues = e + drc['violations'] + drc['unconnected_items'] + drc['schematic_parity']
    xml = files['netlist.xml']
    require(b'<!' not in xml and b'\x00' not in xml, '不支持的网表内容')
    doc = ET.fromstring(xml)
    actual = sorted(
        (node.get('ref'), int(node.get('pin')), net.get('name'))
        for net in doc.findall('./nets/net')
        for node in net.findall('node')
    )
    design = parse(inputs['design.json'])
    expected = sorted((p['ref'], i, n) for p in design['parts'] for i, n in enumerate(p['nets'], 1))
    actual_values = sorted(
        (part.get('ref'), part.findtext('value')) for part in doc.findall('./components/comp')
    )
    expected_values = sorted((part['ref'], part['value']) for part in design['parts'])
    values_match = actual_values == expected_values
    require(expected and design['name'] == name, '任务引脚约定无效')
    return dict(
        task_id=task['task_id'],
        mode=task['mode'],
        reported_os=reply['reported_os'],
        kicad=reply['kicad'],
        pins=len(actual),
        pins_match=actual == expected,
        values_match=values_match,
        changed=sorted(k for k in project_files(name) if files[k] != inputs[k]),
        errors=sum(v['severity'] == 'error' for v in issues),
        warnings=sum(v['severity'] == 'warning' for v in issues),
        erc=len(e),
        drc=len(drc['violations']),
        unconnected=len(drc['unconnected_items']),
        parity=len(drc['schematic_parity']),
        clean=not issues and actual == expected and values_match,
    )


def finish(args):
    task, inputs, ref = bundle(args.task, 'task', args.sha256)
    for name in INPUTS:
        require(read(args.work / name) == inputs[name], '工作副本任务或引脚约定不符')
    files = {k: read(args.work / k) for k in project_files(task['name'])}
    require(args.cli.is_absolute() and args.cli.is_file(), '请提供本机可信 KiCad CLI 绝对路径')
    cli = args.cli.resolve()
    require(not cli.is_relative_to(args.work.resolve()), '不能从工作副本运行程序')
    require(args.note.strip() and len(args.note) <= 1000, '需要提交简短的实际操作记录')
    require(not args.reply.exists(), '回包路径已存在')
    version, out = reports(cli, task['name'], files)
    meta = {k: task[k] for k in ('version', 'mode', 'name', 'task_id')}
    meta.update(
        kind='reply', task_sha256=ref, kicad=version, reported_os=platform.system(), note=args.note
    )
    files.update(out)
    result = assess(task, inputs, meta, files, ref)
    result['sha256'] = write_bundle(args.reply, meta, files)
    return result


def verify(args):
    task, inputs, ref = bundle(args.task, 'task')
    reply, files, digest = bundle(args.reply, 'reply', args.sha256)
    result = assess(task, inputs, reply, files, ref)
    return dict(result, sha256=digest, task_sha256=ref, note=reply['note'])


def main():
    parser = argparse.ArgumentParser(description='PCB 文件交接。仅 finish 调用本机 KiCad。')
    commands = parser.add_subparsers(required=True)
    for fn, positions in [
        (pack, 'source task'),
        (receive, 'task work'),
        (finish, 'task work reply'),
        (verify, 'task reply'),
    ]:
        sub = commands.add_parser(fn.__name__)
        sub.set_defaults(run=fn)
        for key in positions.split():
            sub.add_argument(key, type=Path)
        if fn == pack:
            sub.add_argument('--brief', type=Path, help='明确的正式任务文本。省略为演练。')
        else:
            sub.add_argument('--sha256', required=True, help='verify 传回包摘要，其他传任务包摘要')
        if fn == finish:
            sub.add_argument('--cli', type=Path, required=True)
            sub.add_argument('--note', required=True)
    args = parser.parse_args()
    result = args.run(args)
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0 if result.get('clean', True) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ET.ParseError,
        BadZipFile,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f'交接中止 · {exc}', file=sys.stderr)
        sys.exit(2)
