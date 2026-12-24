import json, re, hashlib, html, time
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
import xml.etree.ElementTree as ET
from pathlib import Path

FEEDS = [
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", "Мир"),
    ("BBC Technology", "https://feeds.bbci.co.uk/news/technology/rss.xml", "Технологии"),
    ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "Наука"),
    ("DW", "https://rss.dw.com/xml/rss-en-top", "Мир"),
    ("France 24", "https://www.france24.com/en/rss", "Мир"),
    ("NASA", "https://www.nasa.gov/feed/", "Наука"),
    ("The Guardian", "https://www.theguardian.com/world/rss", "Мир"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "Технологии"),
    ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml", "Мир"),
]
OUT = Path("site/news.json")
MAX_PER_FEED = 35
MAX_TOTAL = 250

def text_of(node, names):
    for name in names:
        el = node.find(name)
        if el is not None and el.text:
            return el.text.strip()
    return ""

def strip_markup(s):
    s = re.sub(r"<script\\b[^>]*>.*?</script>", " ", s or "", flags=re.I|re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\\s+", " ", html.unescape(s)).strip()

def parse_date(s):
    if not s: return None
    from email.utils import parsedate_to_datetime
    try:
        d = parsedate_to_datetime(s)
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).isoformat()
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z","+00:00"))
            return d.astimezone(timezone.utc).isoformat()
        except Exception: return None

def parse_feed(xml_bytes, source, category):
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel")
    entries = channel.findall("item") if channel is not None else []
    if not entries:
        entries = [e for e in root.iter() if e.tag.rsplit("}",1)[-1] == "entry"]
    out=[]
    for e in entries[:MAX_PER_FEED]:
        def child(*names):
            for x in e:
                if x.tag.rsplit("}",1)[-1] in names:
                    return (x.text or "").strip(), x.attrib
            return "", {}
        title,_=child("title")
        link,attrs=child("link")
        if not link:
            for x in e:
                if x.tag.rsplit("}",1)[-1]=="link" and x.attrib.get("href"):
                    link=x.attrib["href"]; break
        desc,_=child("description","summary","content:encoded","encoded","content")
        pub,_=child("pubDate","published","updated","date")
        title=strip_markup(title); desc=strip_markup(desc)[:420]
        if not title or not link.startswith(("http://","https://")): continue
        out.append({"title":title,"summary":desc,"link":link,"published":parse_date(pub),"source":source,"category":category})
    return out

all_items=[]; source_errors=[]
for name,url,category in FEEDS:
    try:
        req=Request(url,headers={"User-Agent":"RU-Newsroom-RSS/1.0 (+https://github.com/)","Accept":"application/rss+xml, application/atom+xml, application/xml, text/xml"})
        with urlopen(req,timeout=18) as resp:
            body=resp.read(3_000_000)
        all_items.extend(parse_feed(body,name,category))
        print(f"OK {name}")
    except Exception as exc:
        source_errors.append(name)
        print(f"ERROR {name}: {exc}")

seen=set(); unique=[]
for item in all_items:
    normalized=re.sub(r"\\W+"," ",item["title"].lower()).strip()
    key=item["link"].split("?")[0].rstrip("/") or hashlib.sha1(normalized.encode()).hexdigest()
    if key in seen: continue
    seen.add(key); unique.append(item)
unique.sort(key=lambda x:x.get("published") or "",reverse=True)
payload={"updated_at":datetime.now(timezone.utc).isoformat(),"sources_ok":len(FEEDS)-len(source_errors),"sources_total":len(FEEDS),"source_errors":source_errors,"items":unique[:MAX_TOTAL]}
OUT.parent.mkdir(parents=True,exist_ok=True)
OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")
print(f"Saved {len(payload['items'])} items; failed sources: {source_errors}")
