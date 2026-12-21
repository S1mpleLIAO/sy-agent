"""Portable purchasing profile. Never serialize a raw WeKnora response."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from instance import HOME, ROOT, save

PROFILE = ROOT/'agents/procurement'
STATE = HOME/'agent-sync'
TOOLS = {'query_procurement', 'preview_import', 'preview_ledger', 'confirm_import', 'confirm_ledger'}
WRITES = {'confirm_import', 'confirm_ledger'}
BASE = {'agent.json', 'prompt.md', 'mcp.json', 'approvals.json'}
MCP = 'http://wk-procure:9001/mcp'
OPTIONS = set("""
agent_mode agent_type thinking temperature rerank_top_k history_turns allowed_tools
reasoning_effort llm_call_timeout mcp_auth_wait_timeout access_level memory_enabled
attachment_ocr_max_pages attachment_parse_wait_timeout_sec web_fetch_top_n
enable_rewrite max_iterations embedding_top_k fallback_prompt faq_score_boost
citation_enabled context_template rerank_threshold vector_threshold fallback_response
fallback_strategy keyword_threshold web_fetch_enabled multi_turn_enabled web_search_enabled
rewrite_prompt_user audio_upload_enabled faq_priority_enabled image_upload_enabled
question_suggestions supported_file_types data_analysis_enabled max_completion_tokens
rewrite_prompt_system enable_query_expansion image_storage_provider web_search_max_results
retain_retrieval_history faq_direct_answer_threshold attachment_image_understanding
retrieve_kb_only_when_mentioned mcp_selection_mode skills_selection_mode kb_selection_mode
""".split())
MCP_OPTIONS = {'name','description','enabled','usage_instructions','advanced_config'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)+'\n'


def digest(files):
    return hashlib.sha256(encode(files).encode()).hexdigest()


def changes(left, right):
    return sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))


def skill_name(name):
    require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', name),
            '技能名称不符合要求')
    return name


def skill_path(name, path):
    skill_name(name)
    require(isinstance(path, str) and len(path) <= 220 and
            all(re.fullmatch(r'[\w-][\w.-]{0,95}', part) for part in path.split('/')) and
            Path(path).suffix.lower() in ('.md','.txt','.yaml','.yml','.json','.py','.js','.sh','.toml')
            and not re.search(r'(?i)(credentials?|secret|^token|/token|password|config\.json|private.key|^id_rsa)',path),
            '技能含不可移植的路径或文件类型')
    return 'skills/'+name+'/'+path


def screen(files):
    from check import RULES
    rules = list(RULES.values()) + [
        r'(?i)\b(?:Bearer\s+|Basic\s+|xox[baprs]-|eyJ)[a-z0-9_+=./-]{14,}',
        r'(?i)(?:access[_-]?token|bearer[_-]?token|password|secret|api[_-]?key|密码|密钥|令牌)["\x27 ]*\s*[:=：]\s*["\x27]?[a-z0-9_./+=-]{6,}',
        r'(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}|\b1[3-9][0-9]{9}\b',
        r'(?i)\b[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}\b',
        r'(?i)"(?:[a-z_]*(?:password|token|key|secret|credentials|headers|envs)|(?:tenant|user|service|sandbox|model)_id)"\s*:',
    ]
    require(len(files)<=200 and sum(len(s.encode()) for s in files.values())<=4_000_000,
            '配置包过大')
    for path, s in files.items():
        require(len(s.encode())<=512_000 and '\0' not in s,'单个配置文件过大或非文本')
        require(not any(re.search(r, path+'\n'+s) for r in rules),
                '检测到可能的敏感内容，保留上次快照，请在后台排查')


def parse(files):
    require(BASE <= files.keys(), '采购配置不完整')
    screen(files)
    agent, mcp, policy = [json.loads(files[k]) for k in ('agent.json','mcp.json','approvals.json')]
    require(set(agent)=={'schema','name','description','model','settings','skills','installed'}
            and agent['schema']==1 and agent['name'].strip() and files['prompt.md'].strip(),
            '智能体配置格式错误')
    cfg=agent['settings']
    require(set(cfg)<=OPTIONS and cfg['agent_mode']=='smart-reasoning'
            and cfg['agent_type']=='custom' and cfg['kb_selection_mode']=='none'
            and cfg['mcp_selection_mode'] in ('selected','none')
            and cfg['skills_selection_mode'] in ('selected','none'),
            '只支持明确绑定的采购智能体，请检查模式与知识库')
    require(cfg.get('access_level','') in ('','read_only','confirm','auto_write'),
            '未知的助手访问级别')
    require(isinstance(agent['model'],str) and agent['model'].strip(), '对话模型缺失')
    require(set(mcp)==MCP_OPTIONS and type(mcp['enabled']) is bool and mcp['name'].strip() and
            set(mcp['advanced_config']) <= {'timeout','retry_count','retry_delay'} and
            all(type(v) is int for v in mcp['advanced_config'].values()), 'MCP 配置异常')
    require(set(policy)==TOOLS,'工具名称已变化，需同步连接器与首装清单')
    for tool,rule in policy.items():
        require(set(rule)=={'require_approval','enabled','risk'} and
                type(rule['require_approval']) is bool and type(rule['enabled']) is bool
                and rule['risk'] in ('read','probe','write','destructive'), '工具配置无效')
        if tool in WRITES:
            require(rule['require_approval'] and rule['risk'] in ('write','destructive'),'禁止将写入审批降级')
    installed=agent['installed']
    require(isinstance(installed,dict) and isinstance(agent['skills'],list)
            and set(agent['skills']) <= installed.keys()
            and all(type(v) is bool for v in installed.values()),'绑定技能未就绪')
    require(bool(agent['skills']) == (cfg['skills_selection_mode']=='selected'), '技能范围与绑定不符')
    require(len({p.casefold() for p in files})==len(files),'文件名大小写冲突')
    for p in files.keys()-BASE:
        prefix,name,tail=p.split('/',2)
        require(name in installed and skill_path(name,tail)==p,'快照包含意外文件')
    for name in installed:
        md=files.get(skill_path(name,'SKILL.md'),'')
        head=md.split('---',2)
        require(len(head)==3 and not head[0].strip() and
                re.search(r'(?m)^name:\s*["\x27]?'+re.escape(name)+r'["\x27]?\s*$',head[1]),
                '技能缺失或名称不一致')
    return agent,mcp,policy


def read(folder=PROFILE):
    require(not folder.is_symlink() and not folder.parent.is_symlink() and folder.is_dir(),
            '缺少有效快照目录')
    data={}
    for path in folder.rglob('*'):
        require(not path.is_symlink(),'禁止配置软链接')
        if path.is_dir():
            continue
        require(path.is_file() and path.stat().st_size<=512_000 and len(data)<200,'配置文件不符合要求')
        data[path.relative_to(folder).as_posix()]=path.read_bytes().decode()
    parse(data)
    return data


def publish(folder, files):
    """Stage and verify first, then exchange the whole directory in one Linux operation."""
    parse(files)
    require(not folder.is_symlink() and not folder.parent.is_symlink(), '禁止配置软链接')
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent,prefix='.profile-') as tmp:
        stage=Path(tmp)
        for rel,content in files.items():
            save(stage/rel,content)
        require(read(stage)==files,'配置写入验证失败')
        if not folder.exists():
            os.replace(stage,folder)
            return
        require(folder.is_dir(),'配置目录异常')
        # Both paths are on the same filesystem. TemporaryDirectory removes the old tree.
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.renameat2(-100,os.fsencode(stage),-100,os.fsencode(folder),2)!=0:
            raise OSError(ctypes.get_errno(),'无法原子替换快照')


def keep(files, state=STATE):
    key=digest(files)
    base=state/'history'
    dest=base/key
    if not dest.exists():
        publish(dest,files)
    require(read(dest)==files,'本地历史校验失败')
    dest.touch()
    items=sorted((p for p in base.iterdir() if re.fullmatch('[a-f0-9]{64}',p.name)),
                 key=lambda p:p.stat().st_mtime_ns, reverse=True)
    for old in items[20:]:
        shutil.rmtree(old)
    return key
