"""Save a personally supplied SerpApi key locally without echoing it."""
import getpass
import os
from pathlib import Path
import re
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def save_key(path,key):
    key=key.strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,256}',key):
        raise ValueError('格式不正确：请只复制API Key，不要复制网址、引号或说明文字。')
    text=path.read_text(encoding='utf-8') if path.exists() else ''
    lines=text.splitlines(keepends=True)
    out=[]
    for line in lines:
        if re.match(r'^\s*SERPAPI_API_KEY\s*=',line):
            continue
        out.append(line)
    text=''.join(out)
    if text and not text.endswith('\n'):
        text+='\n'
    text+='SERPAPI_API_KEY='+key+'\n'
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
            temporary=Path(f.name)
            os.chmod(f.name,0o600)
            f.write(text)
        os.replace(temporary,path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def main():
    print('SerpApi真实报价配置\n')
    print('1. 在浏览器打开 https://serpapi.com/manage-api-key')
    print('2. 复制你的API Key，然后粘贴到下方。')
    print('粘贴时不显示任何字符是正常现象，粘贴一次后按回车。\n')
    try:
        key=getpass.getpass('API Key（隐藏输入）：')
        save_key(ROOT/'.env',key)
    except (ValueError,EOFError,KeyboardInterrupt) as e:
        print(str(e) if isinstance(e,ValueError) else '\n已取消，配置未修改。')
        return 1
    print('\n已保存到本机 .env，未显示密钥。重启开发服务后生效。')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
