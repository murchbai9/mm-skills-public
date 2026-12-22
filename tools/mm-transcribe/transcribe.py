"""Paste a public note link and get a local timecoded transcript."""
import argparse
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from xhs_audio import extract, Problem
from speech import BASE, recognize

DEFAULT=Path.cwd()/'output'/'transcripts'

def stamp(ms,srt=False):
    secs,frac=divmod(ms,1000)
    minutes,sec=divmod(secs,60)
    hr,minute=divmod(minutes,60)
    if srt:
        return f'{hr:02}:{minute:02}:{sec:02},{frac:03}'
    if hr:
        return f'{hr:02}:{minute:02}:{sec:02}'
    return f'{minutes:02}:{sec:02}'

def export(rows, info, root=DEFAULT):
    if not rows:raise Problem('没有可导出的口播。')
    title=re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]','_',info['title']).strip(' .')[:60] or info.get('note','音视频')
    while len(title.encode('utf-8'))>210:
        title=title[:-1]
    root=Path(root)
    root.mkdir(parents=True, exist_ok=True)
    for i in range(1,10000):
        out=root/(title if i==1 else f'{title} ({i})')
        try:
            out.mkdir()
            break
        except FileExistsError:continue
    else:raise Problem('同名文稿过多。')
    seconds=info['seconds']
    hint='时间为每段的起点。引用前请回听原片，尤其是人名、谐音和数字。'
    if info.get('note'):
        author=info.get('author_id')
        page='https://www.xiaohongshu.com/'
        origin=page+'explore/'+info['note']
        meta=f'[原笔记]({origin})'
        if author and re.fullmatch(r'[\da-f]{24}',author):
            meta+=f'   ·   [作者主页]({page}user/profile/{author})'
        hint+='原笔记链接失效时，可从作者主页按标题查找。'
    else:
        name=re.sub(r'[`\x00-\x1f\x7f]', '_', info['filename'])
        meta=f'本地素材 `{name}`'
    notes=[f'# {title}', '', meta+f'   ·   音轨 {stamp(round(seconds)*1000)}   ·   本机自动转写，未逐字听校', '',
           hint,'']
    if seconds-rows[-1]['end']/1000>6:
        notes.extend(['**请核对片尾**　最后一段识别结果离音轨结束超过 6 秒。',''])
    lines=[]
    cues=[]
    for i,row in enumerate(rows,1):
        word=row['text']
        t=stamp(row['start'])
        notes.append(f'**{t}**　{word}  ')
        lines.append(word)
        cues.append(f"{i}\n{stamp(row['start'],True)} --> {stamp(row['end'],True)}\n{word}\n")
    for name,data in [('逐字稿.txt',lines),('时间码.md',notes),('字幕.srt',cues)]:
        (out/name).write_text('\n'.join(data)+'\n',encoding='utf-8')
    return out

def process(share, root=DEFAULT):
    with TemporaryDirectory(prefix='mm-speech-') as temp:
        info=extract(share,temp)
        rows=recognize(Path(temp)/'speech.wav')
        return export(rows,info,root)

def main():
    ap=argparse.ArgumentParser(description='小红书视频口播转文字，省略参数时可直接粘贴分享文本。')
    ap.add_argument('share',nargs='*',help='一条或多条完整的笔记链接，每条用引号括起')
    ap.add_argument('--out',type=Path,default=DEFAULT,help='输出目录')
    args=ap.parse_args()
    shares=args.share
    if not shares:
        print('请粘贴一条小红书视频分享文案或完整笔记链接，按回车开始。',flush=True)
        for line in sys.stdin:
            if re.search(r'(?:xiaohongshu|xhslink)\.com/',line,re.I):
                shares=[line.strip()]
                break
            if sys.stdin.isatty():print('尚未读到网址。请粘贴包含链接的那一行，或按 Ctrl+C 退出。')
        if not shares:raise Problem('没有收到小红书链接。')
    failed=0
    for share in shares:
        try:
            folder=process(share,args.out)
            print(f'已保存到 {folder}',flush=True)
        except Problem as e:
            failed+=1
            print(e,file=sys.stderr)
        except (OSError,RuntimeError,ValueError) as e:
            failed+=1
            print(f'处理失败（{type(e).__name__}）。请检查联网情况、磁盘空间、本机依赖和链接有效性。',file=sys.stderr)
    return int(failed>0)

if __name__=='__main__':
    os.umask(0o077)
    try:
        raise SystemExit(main())
    except Problem as e:sys.exit(str(e))
    except KeyboardInterrupt:sys.exit('已停止。')
