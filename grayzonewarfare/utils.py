import time
import re
import unicodedata
from collections import OrderedDict
from difflib import SequenceMatcher
from html.parser import HTMLParser
from urllib.parse import quote,unquote,urlsplit


def normalize_text(value):
    value=unicodedata.normalize("NFKD",str(value or "")).encode("ascii","ignore").decode("ascii").casefold()
    return " ".join("".join(character if character.isalnum() else " " for character in value).split())


def clean_text(value):
    return " ".join(str(value or "").replace(" ,",",").replace(" .",".").replace(" ;",";").replace(" :",":").split())


def source_url(title):
    slug=quote(str(title or "").replace(" ","_"),safe="")
    return f"https://gray-zone-warfare.fandom.com/wiki/{slug}"


def is_guide_image(url,caption="",attrs=None,allow_item=False):
    """Keep walkthrough scenes; omit inventory art and wiki decorations."""
    attrs=attrs or {}
    filename=unquote(urlsplit(url).path).split("/revision/",1)[0].rsplit("/",1)[-1]
    filename=re.sub(r"\.(?:png|jpe?g|webp|gif|svg)$","",filename,flags=re.I)
    name=normalize_text(filename)
    label=normalize_text(caption)
    words=set((name+" "+label).split())
    if attrs.get("role")=="presentation" or attrs.get("aria-hidden")=="true":return False
    if words & {"placeholder","missing","broken","transparent","spacer","logo","favicon","checkmark"}:return False
    if name in {"x","cross","red x","red cross","x mark","no image","noimage","image not found"}:return False
    if label in {"x","cross","red x","red cross","x mark","no image","noimage"}:return False
    if not allow_item and words & {"icon","inventory"}:return False
    # A key/sample *location* screenshot is useful; the inventory item itself is not.
    if words & {"map","location","spawn","entrance","entry","screenshot","dovecot","building"}:return True
    if not allow_item and words & {"key","keys","sample","samples"}:return False
    return True


class RequiredItemsParser(HTMLParser):
    """Read only item tables under an explicit Required Items heading."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items=[];self.heading=None;self.required=False;self.depth=0
        self.headers=[];self.row=[];self.cell=None;self.parts=[];self.images=[];self.skip=0

    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if self.skip:
            if tag not in ("img","br","hr","input","meta","link","source","wbr"):self.skip+=1
            return
        if tag in ("script","style","noscript") or "mw-editsection" in values.get("class",""):
            self.skip=1;return
        if re.fullmatch(r"h[1-6]",tag):self.heading=[]
        if tag=="table" and (self.required or self.depth):self.depth+=1
        if not self.depth:return
        if tag=="tr":self.row=[]
        if tag in ("td","th"):
            self.cell=tag;self.parts=[];self.images=[]
        if tag=="br" and self.cell:self.parts.append(" ")
        if tag=="img" and self.cell:
            alt=clean_text(values.get("alt"))
            url=values.get("data-src") or values.get("src") or ""
            if url.startswith("https://"):self.images.append({"url":url,"caption":alt})
            if alt:self.parts.append(alt)

    def handle_data(self,data):
        if self.skip:return
        if self.heading is not None:self.heading.append(data)
        if self.depth and self.cell:self.parts.append(data)

    def handle_endtag(self,tag):
        if self.skip:
            self.skip-=1;return
        if re.fullmatch(r"h[1-6]",tag) and self.heading is not None:
            self.required=normalize_text(" ".join(self.heading))=="required items"
            self.heading=None
        if not self.depth:return
        if tag in ("td","th") and self.cell:
            self.row.append((clean_text(" ".join(self.parts)),self.images,self.cell));self.cell=None
        if tag=="tr" and self.row:
            if any(cell[2]=="th" for cell in self.row):
                self.headers=[normalize_text(cell[0]) for cell in self.row]
            else:
                cells=dict(zip(self.headers,self.row))
                name=cells.get("item name") or cells.get("item")
                if name and name[0]:
                    item={"name":name[0]}
                    for key in ("faction","provided","amount","notes"):
                        item[key]=cells.get(key,("",[],""))[0]
                    icon=cells.get("icon",("",[],""))[1]
                    item["images"]=[image for image in icon if is_guide_image(image["url"],image["caption"],allow_item=True)]
                    self.items.append(item)
        if tag=="table":self.depth-=1


class GuideHTMLParser(HTMLParser):
    """Extract compact guide prose and image references from MediaWiki HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks=[];self.images=[];self._seen_images=set();self._tag="";self._parts=[];self._skip=0;self._block_has_image=False;self._required_heading=False

    def handle_starttag(self,tag,attrs):
        values=dict(attrs);classes=values.get("class","")
        if self._skip:
            if tag not in ("img","br","hr","input","meta","link","source","wbr"):self._skip+=1
            return
        if (tag=="table" and self._required_heading) or tag in ("noscript","script","style") or values.get("id")=="toc" or "mw-editsection" in classes:
            self._skip=1;return
        if tag in ("h2","h3","h4","h5","h6","p","li"):
            self._flush();self._tag=tag;self._parts=[];self._block_has_image=False
        if tag=="img":
            url=re.sub(r"/scale-to-width-down/\d+", "/scale-to-width-down/1000",values.get("data-src") or values.get("src") or "")
            if url.startswith("https://") and url not in self._seen_images and is_guide_image(url,values.get("alt",""),values):
                self._seen_images.add(url);self.images.append({"url":url,"caption":clean_text(values.get("alt"))})
            self._block_has_image=True

    def handle_endtag(self,tag):
        if self._skip:
            self._skip-=1;return
        if tag==self._tag:self._flush()

    def handle_data(self,data):
        if not self._skip and self._tag:self._parts.append(data)

    def _flush(self):
        text=clean_text(" ".join(self._parts))
        if self._tag.startswith("h"):
            self._required_heading=normalize_text(text)=="required items"
        if text and normalize_text(text) not in {"required items","guide"} and "[[" not in text and "]]" not in text and not (self._tag=="li" and self._block_has_image):
            if self._tag in ("h3","h4"):text=f"**{text}**"
            if text not in self.blocks:self.blocks.append(text)
        self._tag="";self._parts=[];self._block_has_image=False

    def result(self):
        self._flush();return {"steps":self.blocks,"images":self.images}


def parse_guide_html(value):
    html=str(value or "")
    items=RequiredItemsParser();items.feed(html);items.close()
    # Required item icons belong with their item data, not the walkthrough gallery.
    parser=GuideHTMLParser();parser.feed(html);parser.close()
    result=parser.result();result["required_items"]=items.items;return result


def attach_guide(page,guide):
    result=dict(page);result["required_items"]=list(guide.get("required_items") or []);result["walkthrough"]=list(guide.get("steps") or []);result["guide_images"]=list(guide.get("images") or []);return result


def record_page(record,data_version=""):
    name=clean_text(record.get("name") or record.get("id") or "Quest result")
    faction=clean_text(record.get("faction"));task_type=clean_text(record.get("task_type"))
    if not task_type and str(record.get("hidden_task","")).casefold()=="true":task_type="Hidden task"
    search_text=" ".join(clean_text(record.get(key)) for key in ("name","alternate","vendor","location","briefing","objectives"))
    return {
        "title":name,
        "guide_only":bool(record.get("_guide_only")),
        "fullurl":source_url(name),
        "vendor":clean_text(record.get("vendor")),
        "location":clean_text(record.get("location")),
        "type":task_type,
        "objectives":[clean_text(record.get("objectives"))] if clean_text(record.get("objectives")) else [],
        "guide":clean_text(record.get("briefing")),
        "walkthrough":[],
        "guide_images":[],
        "faction_specific":bool(faction) or clean_text(record.get("location")).count(",")>=2,
        "faction":faction,
        "updated":str(data_version or ""),
        "image":str(record.get("image") or ""),
        "search_text":search_text,
    }


def page_score(query,page):
    wanted=normalize_text(query);title=normalize_text(page.get("title"));search=normalize_text(page.get("search_text") or title)
    if not wanted or not title:return 0
    wanted_tokens=set(wanted.split());search_tokens=set(search.split());overlap=len(wanted_tokens&search_tokens)/max(1,len(wanted_tokens))
    ratio=SequenceMatcher(None,wanted,title).ratio()
    # Common connecting words must not make an unrelated title a candidate.
    meaningful=wanted_tokens-{"a","an","the","from","of","to","in","on","and","for","with"}
    if not meaningful & search_tokens and ratio<0.8:return 0
    if overlap<0.4 and wanted not in title and title not in wanted and ratio<0.68:return 0
    score=ratio*50+overlap*30
    if title==wanted:score+=100
    elif title.startswith(wanted) or wanted.startswith(title):score+=55
    elif wanted in title:score+=35
    return score


def rank_pages(query,pages,min_score=25):
    ranked=[(page_score(query,page),page) for page in pages]
    return [page for score,page in sorted(ranked,key=lambda item:(-item[0],normalize_text(item[1].get("title")))) if score>=min_score]


def parse_page(page):
    return {
        "title":clean_text(page.get("title") or "Quest result"),
        "url":str(page.get("fullurl") or ""),
        "vendor":clean_text(page.get("vendor")),
        "location":clean_text(page.get("location")),
        "type":clean_text(page.get("type")),
        "objectives":[clean_text(item) for item in page.get("objectives",[]) if clean_text(item)],
        "guide":clean_text(page.get("guide")),
        "walkthrough":[clean_text(item) for item in page.get("walkthrough",[]) if clean_text(item)],
        "required_items":[dict(item) for item in page.get("required_items",[]) if isinstance(item,dict)],
        "guide_images":[dict(item) for item in page.get("guide_images",[]) if isinstance(item,dict) and str(item.get("url","")).startswith("https://")],
        "faction_specific":bool(page.get("faction_specific")),
        "faction":clean_text(page.get("faction")),
        "updated":str(page.get("updated") or ""),
        "image":str(page.get("image") or ""),
    }


class TTLCache:
    def __init__(self,ttl=600,max_entries=128,clock=None):
        self.ttl=max(1,float(ttl));self.max_entries=max(1,int(max_entries));self.clock=clock or time.monotonic;self.data=OrderedDict()

    def get(self,key):
        item=self.data.get(key)
        if not item:return None
        if self.clock()-item[0]>=self.ttl:
            self.data.pop(key,None);return None
        self.data.move_to_end(key);return item[1]

    def set(self,key,value):
        self.data[key]=(self.clock(),value);self.data.move_to_end(key)
        while len(self.data)>self.max_entries:self.data.popitem(last=False)

    def clear(self):self.data.clear()
