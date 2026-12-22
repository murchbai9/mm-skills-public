"""Extract speech from a public Xiaohongshu share in a local temporary directory."""
from pathlib import Path
import os, re, shutil, socket, subprocess, tempfile, urllib.request, urllib.parse, urllib.error
import yt_dlp

class Problem(Exception):
    pass

class Quiet:
    def debug(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass

def local_connection():
    """Ignore only stale loopback proxy variables, in this command's own process."""
    for key in ('ALL_PROXY','HTTP_PROXY','HTTPS_PROXY','all_proxy','http_proxy','https_proxy'):
        if not os.environ.get(key):continue
        try:
            u=urllib.parse.urlsplit(os.environ[key])
            if u.hostname not in ('localhost','::1','127.0.0.1') or not u.port:continue
            with socket.create_connection((u.hostname,u.port),timeout=.5):pass
        except ConnectionRefusedError:
            os.environ.pop(key,None)
        except (ValueError,OSError):
            pass

def note_url(text):
    m = re.search(r'https?://(?:[\w-]+\.)*(?:xiaohongshu\.com|xhslink\.com)/[a-zA-Z0-9_/?.=&%+~@:#-]+', text, re.I)
    if not m:
        raise Problem('没有找到小红书笔记网址。可以直接粘贴整段分享文字。')
    u = urllib.parse.urlsplit(m.group().rstrip('.,'))._replace(scheme='https', fragment='')
    short = u.hostname in ('xhslink.com','www.xhslink.com')
    if short:
        class Redirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                host = urllib.parse.urlsplit(newurl).hostname or ''
                if host == 'xiaohongshu.com' or host.endswith('.xiaohongshu.com'):
                    self.target = newurl
                    return None
                if host not in ('xhslink.com','www.xhslink.com'):
                    raise Problem('短链没有指向小红书笔记。')
                return super().redirect_request(req,fp,code,msg,headers,newurl)
        rd=Redirect()
        try:
            with urllib.request.build_opener(rd).open(u.geturl(),timeout=15) as r:
                u=urllib.parse.urlsplit(r.geturl())
        except urllib.error.HTTPError:
            if not hasattr(rd,'target'):
                raise Problem('短链暂时无法展开，请从原笔记重新复制链接。') from None
            u=urllib.parse.urlsplit(rd.target)
    if not (u.hostname == 'xiaohongshu.com' or (u.hostname or '').endswith('.xiaohongshu.com')):
        raise Problem('请使用小红书作品链接。')
    match = re.fullmatch(r'/(?:explore|discovery/item|user/profile/[\da-f]{24})/([\da-f]{24})/?',u.path,re.I)
    if not match:
        if short:raise Problem('分享短链没有打开具体作品，可能已过期。请复制浏览器中完整的笔记地址，保留问号后面的内容。')
        raise Problem('没找到具体笔记。请点进单条作品，再复制链接。')
    path = u.path if u.path.startswith('/discovery/item/') else '/explore/'+match[1]
    return urllib.parse.urlunsplit(('https','www.xiaohongshu.com',path,u.query,'')),match[1]

def extract(text, directory):
    local_connection()
    url, note = note_url(text)
    path = Path(directory)/'speech.wav'
    ff = shutil.which('ffmpeg') or str(Path.home()/'.local/bin/ffmpeg')
    if not Path(ff).is_file():
        raise Problem('找不到 FFmpeg。')
    with yt_dlp.YoutubeDL({'quiet':True,'noplaylist':True,'logger':Quiet(),'socket_timeout':25,'retries':1}) as dl:
        try:
            d = dl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError:
            raise Problem('小红书没有返回可用的视频。请保留问号后的完整参数，从作品页重新复制可公开播放的链接。') from None
        if d.get('id') != note: raise Problem('返回的笔记编号与链接不一致。')
        duration = float(d.get('duration') or 0)
        title = re.sub(r'[\x00-\x1f\x7f]', '', d.get('title') or note)
        print(f'已识别《{title}》  {duration:.1f} 秒',flush=True)
        streams = [f for f in d.get('formats',[]) if f.get('acodec')!='none' and
                   (urllib.parse.urlsplit(f.get('url','')).hostname or '').endswith(('.xhscdn.com','.xiaohongshu.com'))]
        streams.sort(key=lambda f:(-(f.get('abr') or 0),f.get('filesize') or 10**12))
        for f in streams:
            try:
                with tempfile.TemporaryDirectory(dir=directory) as stage:
                    tmp=Path(stage)/'source.mp4'
                    addr=urllib.parse.urlsplit(f['url'])._replace(scheme='https').geturl()
                    with dl.urlopen(addr) as src, tmp.open('wb') as out:
                        shutil.copyfileobj(src,out,1024*256)
                    subprocess.run([ff,'-nostdin','-loglevel','error','-y','-i',str(tmp),'-map','0:a:0',
                                  '-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(path)],check=True,stderr=subprocess.DEVNULL)
                    import wave
                    with wave.open(str(path)) as wav:
                        actual=wav.getnframes()/wav.getframerate()
                    if actual<0.5 or (duration>0 and abs(actual-duration)>max(2,duration*.02)):continue
                    return {'title':title,'note':note,'author_id':d.get('uploader_id'),'seconds':round(actual,3)}
            except (OSError,subprocess.CalledProcessError,yt_dlp.networking.exceptions.RequestError):
                continue
    raise Problem('没有取得完整音轨，未生成文稿。')
