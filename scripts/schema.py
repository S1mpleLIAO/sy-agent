"""Render the field dictionary from versioned DocTypes. No connection to a site."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT/'apps/procurement/senyuan/senyuan/doctype'
TARGET = ROOT/'docs/DATA_MODEL.md'


def cell(v):
    return str(v or '').replace('|','\\|').replace('\r','').replace('\n','、')


def generate():
    docs = sorted(DIR.glob('*/*.json'))
    out = ['# 采购数据字典','','本页由 `python3 scripts/schema.py` 从标准 DocType JSON 生成。修改字段定义后重新生成。站点自定义字段、权限覆盖和 Frappe 自带的 `name`、`creation`、`modified` 等字段单独管理。','']
    keys = set()
    for path in docs:
        d=json.loads(path.read_text())
        if d['name'] in keys or d['doctype']!='DocType' or d['module']!='Senyuan':
            raise ValueError(path)
        keys.add(d['name'])
        fields={x['fieldname']:x for x in d['fields']}
        order=d['field_order']
        if set(order)!=set(fields) or len(fields)!=len(order) or len(fields)!=len(d['fields']):
            raise ValueError('请检查字段、重复名称和 field_order '+path.stem)
        if not path.with_suffix('.py').is_file():
            raise ValueError('未找到控制器 '+path.stem)
        link=path.relative_to(ROOT).as_posix()
        out.extend(['## '+d['name'],'',
            '[模型定义](../'+link+') · [控制器](../'+link[:-5]+'.py) · 数据表 `tab'+d['name']+'` · '+('子表' if d.get('istable') else '主表')+' · '+str(len(order))+' 个字段','',
            '命名规则为 `'+(d.get('autoname') or '框架默认')+'`。','',
            '| 字段 | 业务名称 | 类型 | 选项或关联 | 属性 |','|---|---|---|---|---|'])
        for key in order:
            f=fields[key]
            attrs='、'.join(name for opt,name in [('reqd','必填'),('unique','唯一'),('read_only','只读'),('hidden','隐藏'),('in_list_view','标准列表')] if f.get(opt))
            out.append('| '+' | '.join(map(cell,['`'+key+'`',f.get('label'),f['fieldtype'],f.get('options','') or '—',attrs or '—']))+' |')
        out.append('')
    return '\n'.join(out)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    text=generate()
    if args.check:
        if not TARGET.exists() or text!=TARGET.read_text():
            raise SystemExit('请更新数据字典，运行 python3 scripts/schema.py')
        print('数据字典与源码一致')
    else:
        TARGET.write_text(text)

