"""Announcement-body extraction adapted from the original review desk."""
from html.parser import HTMLParser
import re
import news_errors as svc

def plain(html):
    from news_backend import TextParser
    p=TextParser(); p.feed(html)
    return '\n'.join(' '.join(line.split()) for line in ''.join(p.parts).splitlines() if line.strip())

class ArticleParser(HTMLParser):
    """Capture only the first article body, excluding navigation and footer."""
    def __init__(self):
        super().__init__();self.depth=0;self.capture=False;self.done=False;self.parts=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if not self.done and not self.capture and 'field--name-body' in attrs.get('class','').split():
            self.capture=True;self.depth=1;return
        if self.capture:
            if tag not in ('br','hr','img','input','meta','link'):self.depth+=1
            if tag in ('p','li','br','h2','h3'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if self.capture:
            if tag in ('p','li'):self.parts.append('\n')
            if tag not in ('br','hr','img','input','meta','link'):self.depth-=1
            if self.depth==0:self.capture=False;self.done=True
    def handle_data(self,data):
        if self.capture:self.parts.append(data)

class AgencyBodyParser(HTMLParser):
    def __init__(self,publisher):
        super().__init__();self.publisher=publisher;self.depth=0;self.done=False;self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);classes=attrs.get('class','').split()
        targets={'OCC':'occgov-issuance-content','NCUA':'field-type-text_with_summary'}
        matches=(self.publisher=='Federal Reserve' and attrs.get('id')=='article' or
                 self.publisher=='Fed Consumer Credit' and attrs.get('id')=='content' or
                 targets.get(self.publisher,'field--name-body') in classes)
        if self.depth==0 and not self.done and matches:self.depth=1;return
        if self.depth:
            if tag not in ('br','hr','img','input','meta','link','source'):self.depth+=1
            if tag in ('script','style','nav','footer','aside'):self.skip+=1
            if tag in ('p','li','br','h2','h3'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if self.depth:
            if tag in ('script','style','nav','footer','aside'):self.skip=max(0,self.skip-1)
            if tag in ('p','li','h2','h3'):self.parts.append('\n')
            if tag not in ('br','hr','img','input','meta','link','source'):self.depth-=1
            if self.depth==0:self.done=True
    def handle_data(self,text):
        if self.depth and not self.skip:self.parts.append(text)

def article_text(html,publisher='FinCEN'):
    if publisher=='FinCEN':
        article=re.search(r'<article\b[^>]*>(.*?)</article>',html,re.S|re.I)
        if not article:raise svc.SetupError('The source page has no identifiable announcement article.')
        p=ArticleParser();p.feed(article[1])
    else:
        if publisher not in ('FDIC','CFTC','SEC','OCC','NCUA','Federal Reserve'):
            scope=re.search(r'<article\b[^>]*>(.*?)</article>',html,re.S|re.I)
            if scope:html=scope[0]
        if publisher in ('FDIC','CFTC','SEC'):
            article=re.search(r'<article\b[^>]*>(.*?)</article>',html,re.S|re.I)
            if not article:raise svc.SetupError('The source page has no identifiable announcement article.')
            html=article[1]
        p=AgencyBodyParser(publisher);p.feed(html)
    text='\n'.join(' '.join(line.split()) for line in ''.join(p.parts).splitlines() if line.strip() and line.strip()!='###')
    if len(text)<80 and publisher not in ('FinCEN','FDIC','CFTC','SEC','OCC','NCUA','Federal Reserve'):
        body=re.search(r'<article\b[^>]*>(.*?)</article>',html,re.S|re.I)
        if not body:body=re.search(r'<main\b[^>]*>(.*?)</main>',html,re.S|re.I)
        if body:
            cleaned=re.sub(r'<(?:nav|footer|aside)\b[^>]*>.*?</(?:nav|footer|aside)>','',body[1],flags=re.S|re.I)
            text=plain(cleaned)
    if len(text)<80:raise svc.SetupError('The announcement has too little readable text to prepare a brief.')
    if len(text)>40000:raise svc.SetupError('The announcement is too long for this prototype; open the original source.')
    return text

