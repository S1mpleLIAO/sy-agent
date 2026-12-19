"""Literal assignments only. The configuration is never sourced by a shell."""
from pathlib import Path

def parse(path):
    def pairs(file):
        result={}
        for n,line in enumerate(file.read_text().splitlines(),1):
            line=line.strip()
            if not line or line.startswith('#'):continue
            key,sep,value=line.partition('=')
            key=key.strip()
            value=value.strip()
            if not sep or key in result or '\0' in value:
                raise ValueError(f'请检查环境文件第 {n} 行')
            if len(value)>=2 and value[0] in ("'",'"') and value[-1]==value[0]:
                value=value[1:-1]
            result[key]=value
        return result
    defaults=pairs(Path(__file__).resolve().parents[1]/'.env.example')
    values=pairs(path)
    if set(values)-set(defaults):raise ValueError('存在未知配置项，请核对 .env.example')
    return {**defaults,**values}
