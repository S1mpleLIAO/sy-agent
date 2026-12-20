"""Deterministic procurement edits. Never interpret an empty list as 'all'."""
from copy import deepcopy


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def merge(previous, changes, op, available):
    """Each edit is relative to the saved selection. Only replace/all resets the scope."""
    check(op in ('replace', 'all', 'add', 'remove', 'assign', 'resume'), '请说明调整方式')
    if op == 'resume':
        check(previous and not changes, '没有可恢复的草稿，或恢复时夹带了修改')
        return deepcopy(previous)
    check(isinstance(changes, list) and 0 < len(changes) <= 50, '请明确指定采购计划')
    reset = op in ('all','replace')
    check(reset or previous, '没有草稿，请先明确完整范围')
    old = {p['no']:p for p in previous}
    plans = {} if reset else deepcopy(old)
    seen = set()
    for edit in changes:
        no = edit.get('no')
        check(isinstance(no, str) and no and no not in seen, '计划编号缺失或重复')
        seen.add(no)
        current = old.get(no, {})
        p = plans.setdefault(no,dict(no=no,numbers=[],choices=[]))
        nums = edit.get('numbers')
        rows = edit.get('choices', [])
        check(isinstance(rows,list) and all(isinstance(r,dict) for r in rows), '分配格式错误')
        keys = [r.get('n') for r in rows]
        check(all(type(i) is int and i>0 for i in keys) and len(keys)==len(set(keys)), '请核对供应商对应行号')
        if op=='all':
            check('numbers' not in edit, '全部采购无需传行号，空范围不能代表全部')
            nums = available(no)
        if op=='assign' and 'numbers' not in edit:
            nums = keys
        check(isinstance(nums,list) and nums and all(type(i) is int and i>0 for i in nums)
              and len(set(nums))==len(nums), '必须明确选择有效且不重复的行号，空范围不生成')
        ids = set(nums)
        check(set(keys)<=ids, '供应商与所选范围不符')
        if op=='remove':
            check(not rows and ids <= set(p['numbers']), '只能移除已选行，不能同时修改供应商')
            p['numbers']=[i for i in p['numbers'] if i not in ids]
        elif op=='assign':
            check(ids==set(keys) and ids<=set(p['numbers']), '只能修改已选行的供应商，新增行请先追加')
        else:
            p['numbers']=sorted(set(p['numbers']) | ids)
        if not p['numbers']:
            del plans[no]
            continue
        picks={c['n']:deepcopy(c) for c in current.get('choices',[]) if c['n'] in p['numbers']}
        for row in rows:
            n=row['n']
            selected=[k for k in ('link','vendor','split') if k in row]
            check(len(selected)<=1 and all(row[k] for k in selected), '请明确供应商、拆分或关联三者之一')
            pick=picks.setdefault(n,dict(n=n))
            if selected:
                for k in ('vendor','link','split','reason','over','close'):
                    pick.pop(k,None)
                if 'link' in row:
                    pick.pop('separate',None)
            pick.update(deepcopy(row))
        p['choices']=list(picks.values())
        # Carry an acknowledged new supplier across edits, never silently extend consent to a different name.
        def names(items):
            return {part["vendor"] for item in items for part in (item.get("split") or [item]) if part.get("vendor")}
        p["add_supplier"]=edit.get("add_supplier") is True or (
            "add_supplier" not in edit and current.get("add_supplier") is True and
            names(p["choices"]) <= names(current.get("choices",[])))
    check(len(plans)<=50, '一次最多处理五十份计划')
    return list(plans.values())
