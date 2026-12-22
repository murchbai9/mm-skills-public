"""MM long-form reader. Only allow public publisher paths or explicit X API mode."""
import argparse, datetime, hashlib, json, os, plistlib, re, sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError
from bs4 import BeautifulSoup, Comment, NavigableString
import yaml

MAX = 32 * 1024 * 1024
PUBLIC_PATHS = {
    "m.thepaper.cn": r"/newsDetail_forward_\d+",
    "36kr.com": r"/p/\d+", "www.36kr.com": r"/p/\d+", "ad.36kr.com": r"/p/\d+",
    "somethingbig.ai": r"/[a-z0-9-]+",
}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def published(url):
    u=urlsplit(url)
    if (u.scheme!='https' or u.netloc not in PUBLIC_PATHS or
            not re.fullmatch(PUBLIC_PATHS[u.netloc],u.path)):
        raise ValueError('仅支持已核实的公开刊载站点与文章路径。其他来源用正常网页工具或本人提供的文件。')
    canonical=urlunsplit((u.scheme,u.netloc,u.path,'',''))
    req=Request(canonical, headers={'Accept':'text/html','User-Agent':'MMArticleReader/1.0'})
    with build_opener(NoRedirect, ProxyHandler({})).open(req,timeout=25) as r:
        if r.headers.get_content_type() not in ('text/html','application/xhtml+xml'):
            raise ValueError('响应并非公开文章 HTML。')
        data=r.read(8*1024*1024+1)
    if len(data)>8*1024*1024: raise ValueError('网页过大。')
    return parse_html(data,canonical,online=True)

def basic(source,**args):
    return dict(dict(source=source, title='',author='',date='',url='',body='',images=[],warnings=[],status='body_available'),**args)

def safe_link(value):
    try:
        u=urlsplit(str(value or ''))
        if u.scheme!='https' or not u.hostname or u.username or u.password: return ''
        return urlunsplit((u.scheme,u.netloc,u.path,'',''))
    except ValueError: return ''

def clean_text(x):
    return re.sub('[ \t\u00a0\u3000]+',' ',x.replace('\u200b','').replace('\r','')).strip()

def html_blocks(root, doc):
    for el in root.select('script,style,button,nav,iframe,form,svg,noscript,template,[hidden],footer,[aria-hidden="true"]'):
        el.decompose()
    out=[]
    def visit(el):
        if isinstance(el, Comment): return
        if isinstance(el,NavigableString):
            if str(el).strip():out.append(re.sub(r'\s+',' ',str(el)))
            elif str(el)==' ':out.append(' ')
            return
        if el.name=='br': out.append('\n');return
        if el.name=='img':
            idx=len(doc['images'])+1
            raw=el.get('data-src') or el.get('data-original') or el.get('src')
            doc['images'].append({'index':idx,'alt':el.get('alt','')[:180],'reference_present':bool(raw)})
            out.append(f'\n[图 {idx}]\n')
            return
        if el.name in ('video','audio'):
            out.append('\n[音视频未解析]\n')
            return
        block=el.name in ('p','div','section','li','article','blockquote','tr','pre','figcaption','h1','h2','h3','h4','h5','h6')
        if block:out.append('\n')
        if el.name in ('h1','h2','h3','h4','h5','h6'):out.append('#'*int(el.name[-1])+' ')
        if el.name=='li':out.append('• ')
        for child in el.children:visit(child)
        if el.name in ('th','td'):out.append(' | ')
        if block:out.append('\n')
    visit(root)
    return '\n\n'.join(clean_text(x) for x in ''.join(out).splitlines() if clean_text(x))

def parse_html(data,url='',online=False):
    soup=BeautifulSoup(data,'lxml')
    def text(selector):
        el=soup.select_one(selector)
        return el.get_text(' ',strip=True) if el else ''
    def meta(tag):
        el=soup.select_one(f'meta[property="{tag}"],meta[name="{tag}"]')
        return el.get('content','').strip() if el else ''
    link=safe_link(url or meta('og:url'))
    d=basic('公开刊载页' if online else '本地 HTML',url=link,
            title=text('#activity-name') or text('h1') or meta('og:title') or text('title'),
            date=text('#publish_time') or text('time') or meta('article:published_time'),
            author=text('#js_author_name') or meta('author') or meta('article:author'))
    root=None
    if soup.select_one('#js_content,#js_image_desc,#activity-name') or urlsplit(link).hostname=='mp.weixin.qq.com':
        root=soup.select_one('#js_content') or soup.select_one('#js_image_desc')
        d.update(source='本地公众号文章',account=text('#js_name') or text('#js_wx_follow_nickname'))
    elif soup.select_one('[data-testid="twitterArticleRichTextView"],[data-testid="twitterArticleReadView"],[data-testid="tweetText"]'):
        root=soup.select_one('[data-testid="twitterArticleRichTextView"]') or soup.select_one('[data-testid="twitterArticleReadView"]')
        if root:
            d.update(source='本地 X Article',title=text('[data-testid="twitterArticleReadView"] h1') or d['title'])
        else:
            root=soup.select_one('[data-testid="tweetText"]')
            d.update(source='本地 X 帖子',status='preview_only')
            d['warnings'].append('仅定位到一条帖子，可能是短预览。')
        if soup.select_one('[data-testid="tweet-text-show-more-link"]'):d['status']='preview_only'
    elif soup.select_one('.articleDetailContent'):
        root=soup.select_one('.articleDetailContent')
        d.update(source='36氪刊载页' if online else '36氪本地副本',account=text('.title-icon-item.item-a'),date=text('.item-time').strip('· ') or d['date'])
    elif soup.select_one('[class*="cententWrap__"]'):
        root=soup.select_one('[class*="cententWrap__"]')
        d.update(source='澎湃新闻刊载页' if online else '澎湃新闻本地副本',account=text('main span[class*="name__"]'))
    elif soup.find('article'):
        root=soup.find('article')
        d.update(date=text('.byline span:nth-of-type(2)') or d['date'])
        if len(soup.select('article'))>1:
            d['warnings'].append('有多个文章区域，仅取第一篇，需核对标题和范围。')
            d['status']='preview_only'
    elif not online:
        root=soup.select_one('main,[role="main"]')
        if root is not None:
            d['warnings'].append('仅识别主区域，需检查页面杂项。')
    if root is None:
        return dict(d,status='not_available',warnings=['无法定位文章正文，未把元数据或页面提示当成内容。'])
    for a in root.select('a[href]'):
        candidate=safe_link(a.get('href'))
        if re.fullmatch(r'https://mp[.]weixin[.]qq[.]com/s/[A-Za-z0-9_-]+',candidate) and a.get_text(strip=True) in ('阅读原文','原文链接'):
            d['original_link_as_printed']=candidate
            if a.get_text(strip=True)=='阅读原文':a.decompose()
    if urlsplit(link).hostname=='somethingbig.ai':
        for item in root.select('.agent-callout,.followcard'):item.decompose()
    d['body']=html_blocks(root,d)
    credit=re.search(r'作者[：:]\s*([^，。\n丨|]{1,48})',d['body'][-450:])
    if credit:
        d['byline_at_end']=credit.group(1).strip()
        if d['source'].startswith(('36氪','澎湃')):d['author']=d['byline_at_end']
    if '经授权发布' in d['body'][-450:]:d['authorization_line_present']=True
    return d

def textfile(s):
    s=s.replace('\r\n','\n').replace('\r','\n').lstrip('\ufeff')
    doc=basic('本地文本')
    fm=re.match(r'^---\n(.{1,8192}?)\n---[ \t]*\n',s,re.S)
    if fm:
        try:
            obj=yaml.load(fm[1],Loader=yaml.BaseLoader)
            if isinstance(obj,dict):
                for name,keys in {'title':['title'],'author':['author'],'date':['pubDate','date','published'],'account':['wechatName','account'],'url':['sourceUrl','url']}.items():
                    for key in keys:
                        if type(obj.get(key))==str:
                            doc[name]=safe_link(obj[key]) if name=='url' else obj[key][:350]
                            break
                s=s[fm.end():]
        except yaml.YAMLError:doc['warnings'].append('文档头部字段不规范，按普通文字保留。')
    def marker(m):
        doc['images'].append({'index':len(doc['images'])+1,'alt':m[1][:180]})
        return '[图 %d]'%len(doc['images'])
    doc['body']=re.sub(r'!\[([^\]\n]*)\]\([^\n)]*\)',marker,s).strip()
    if not doc['title'] and s.startswith('# '):doc['title']=s.splitlines()[0][2:].strip()
    return doc

def localfile(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>MAX:raise ValueError('请选择 32 MiB 内的普通文件。')
    ext=path.suffix.lower()
    if ext in ('.docx','.pdf'):
        from doc_import import read_doc
        return read_doc(path)
    payload=path.read_bytes()
    if ext in ('.htm','.html'):
        try:payload=payload.decode('utf-8-sig')
        except UnicodeDecodeError:pass
        return parse_html(payload)
    if ext in ('.mht','.mhtml'):
        from email import policy
        from email.parser import BytesParser
        message=BytesParser(policy=policy.default).parsebytes(payload)
        part=next((x for x in message.walk() if x.get_content_type()=='text/html'),None)
        if part is None: raise ValueError('归档中没有可用的 HTML 正文。')
        raw=part.get_payload(decode=True)
        enc=part.get_content_charset()
        if enc in ('utf-8','utf8','gbk','gb18030','big5'):
            raw=raw.decode(enc,errors='replace')
        return parse_html(raw,part.get('Content-Location',''))
    if ext in ('.webarchive',):
        main=plistlib.loads(payload)['WebMainResource']
        data=main['WebResourceData']
        if not isinstance(data,bytes) or len(data)>MAX:raise ValueError('网页归档的正文不正确。')
        enc=str(main.get('WebResourceTextEncodingName') or 'utf-8').lower()
        if enc in ('utf-8','utf8','gbk','gb18030','utf-16','big5'):
            data=data.decode(enc,errors='replace')
        return parse_html(data,main.get('WebResourceURL',''))
    if ext in ('.md','.txt','.markdown'):
        return textfile(payload.decode('utf-8-sig'))
    if ext=='.json':
        from xread import parse_x
        raw=json.loads(payload)
        if isinstance(raw,dict) and raw.get('format')=='mm-read-v1':
            body=raw.get('body')
            if not isinstance(body,str) or raw.get('digest')!=hashlib.sha256(body.encode()).hexdigest()[:16]:
                raise ValueError('本地分段文件已变动，请核对版本。')
            raw['source']='本地分段文件 · '+str(raw['source'])
            return raw
        doc=parse_x(raw)
        doc['source']='本地 JSON · '+doc['source']
        return doc
    raise ValueError('请提供 HTML、MHTML、WebArchive、Markdown、TXT、PDF、DOCX 或 X 官方响应 JSON。')

def assess(d):
    text=(d.get('body') or '').strip()
    d['body']=text
    plain=re.sub(r'\[(?:图\s*\d+|第\s*\d+\s*页|音视频未解析)\]','',text)
    lines=[l.strip() for l in plain.splitlines() if l.strip()]
    if d['status']=='not_available':
        pass
    elif not lines or not re.sub(r'https?://\S+','',plain).strip():
        d['status']='not_available'
        d['warnings'].append('没有可核对的文字正文。纯图片或扫描件需另看原图。')
    elif re.search(r'(展开全文|剩余内容需付费|此内容需要付费|登录后阅读全文|内容已被删除|阅读剩余|\bShow more\b|Continue reading|Subscribe to read|环境异常|请完成验证)',text[-500:],re.I):
        d['status']='preview_only'
        d['warnings'].append('末段含截断、付费或验证提示，需人工核对。')
    elif d['status']=='body_available' and len(re.sub(r'\s','',plain))<160:
        d['status']='preview_only'
        d['warnings'].append('文本很短，不能认定为长文。')
    if '\ufffd' in text:d['warnings'].append('出现字符解码替换，请复核。')
    remaining=list(lines)
    footer=re.compile(r'^(?:[>／/ ]*(?:作者[：:]|原标题[：:]|投稿或爆料|本文来自微信公众号|本文转载自|阅读原文$|版权声明[：:]|责任编辑[：:])|Thank you to .{1,180}reviewing early drafts)')
    while remaining and footer.match(remaining[-1]):remaining.pop()
    d['last_without_credits']=remaining[-1][-100:] if remaining else ''
    d.update(format='mm-read-v1',nonspace_characters=len(re.sub(r'\s','',plain)),text_blocks=len(lines),
             image_count=len(d.get('images',[])),first=lines[0][:70] if lines else '',
             last=lines[-1][-85:] if lines else '',digest=hashlib.sha256(text.encode()).hexdigest()[:16],
             checked_at=datetime.datetime.now().astimezone().isoformat(timespec='seconds'))
    return d

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=['file','publisher','x'])
    ap.add_argument('target')
    ap.add_argument('--allow-paid',action='store_true',help='Only for explicit X API billing approval.')
    ap.add_argument('--section',type=int,help='Read a 4000-character segment, 1-based.')
    ap.add_argument('--save',help='Local path for a new private JSON copy. Does not overwrite.')
    args=ap.parse_args()
    if args.mode!='file' and args.section is not None:
        raise ValueError('请先用 --save 保存一次，再用 file 对本地副本逐段读取。')
    if args.mode=='x':
        from xread import read_x
        doc=read_x(args.target,allow_paid=args.allow_paid)
    elif args.mode=='publisher':doc=published(args.target)
    else:doc=localfile(args.target)
    doc=assess(doc)
    if args.save and doc['status']=='body_available':
        with open(args.save,'x',encoding='utf-8',opener=lambda path,flags: os.open(path,flags,0o600)) as fh:
            json.dump(doc,fh,ensure_ascii=False,indent=2)
    b=doc.pop('body')
    doc['sections']=(len(b)+3999)//4000
    if args.section is not None:
        if not 1<=args.section<=doc['sections']: raise ValueError('正文分段编号超出范围。')
        doc['text']=b[(args.section-1)*4000:args.section*4000]
    if len(doc.get('images',[]))>4: doc['images']=doc['images'][:4]
    print(json.dumps(doc,ensure_ascii=False))
    return 0 if doc['status']=='body_available' else 2

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:
        msg=str(e) if type(e) in (ValueError, FileExistsError) else type(e).__name__
        if isinstance(e,HTTPError):msg=f'HTTP {e.code}，未跟随重定向或继续尝试。'
        print(json.dumps({'status':'not_available','message':msg[:200]},ensure_ascii=False))
        sys.exit(2)
