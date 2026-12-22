"""Local-only Chinese speech recognition on Apple Silicon."""
from pathlib import Path
from xhs_audio import Problem
import os
BASE=Path(__file__).resolve().parent
MODEL=BASE/'.models/whisper-large-v3-turbo'

def recognize(wav, *, clip='0', allow_empty=False):
    if not (MODEL/'weights.safetensors').is_file():
        raise Problem('找不到本地 Whisper 模型文件。')
    os.environ['HF_HUB_OFFLINE']='1'
    os.environ['PATH']=os.environ.get('PATH','')+os.pathsep+str(Path.home()/'.local/bin')
    from opencc import OpenCC
    import mlx_whisper
    conv=OpenCC('t2s')
    print('正在本机识别中文口播…',flush=True)
    result=mlx_whisper.transcribe(str(wav),path_or_hf_repo=str(MODEL),task='transcribe',
        language='zh',word_timestamps=True,condition_on_previous_text=False,
        clip_timestamps=clip,verbose=None)
    rows=[]
    def add(text, t0, t1):
        text=conv.convert(text.strip())
        if not text: return
        start=max(round(t0*1000),rows[-1]['end'] if rows else 0)
        end=max(round(t1*1000),start+1)
        rows.append(dict(start=start,end=end,text=text))
    for seg in result['segments']:
        words=seg.get('words',[])
        if not words or (len(seg['text'])<=28 and seg['end']-seg['start']<=6):
            add(seg['text'],seg['start'],seg['end'])
            continue
        text=''
        for w in words:
            if not text: t0=w['start']
            text+=w['word']
            if (len(text)>=6 and text.endswith(tuple('。！？.?!，,'))) or len(text)>=22 or w['end']-t0>5:
                add(text,t0,w['end'])
                text=''
        if text:add(text,t0,words[-1]['end'])
    if not rows and not allow_empty:
        raise Problem('没有识别到人声，未生成文稿。')
    return rows
