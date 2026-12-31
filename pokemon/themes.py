"""Original handheld-style landscapes and card layouts. No remote assets."""
from random import Random

from PIL import Image, ImageColor, ImageDraw, ImageFont

# Shell, highlight, paper, sky, horizon, ground.
REGIONAL = {
    "kanto": ("#932f39", "#ffcb55", "#fff5db", "#75c9ff", "#568c72", "#acd769"),
    "johto": ("#56324c", "#ffb948", "#fff0ce", "#ffa68a", "#985578", "#f3ba60"),
    "hoenn": ("#07557c", "#58f4ce", "#e0fffa", "#69ceff", "#168683", "#27b7ca"),
    "sinnoh": ("#464282", "#9df4ff", "#f3f5ff", "#96bcf7", "#6975a9", "#dcecf8"),
    "unova": ("#152237", "#53eed2", "#e3f2fc", "#3c557c", "#243451", "#53657c"),
}


def panorama(region, size):
    """Draw on a small pixel grid, then scale without smoothing edges."""
    _, accent, paper, sky, distant, ground = REGIONAL[region]
    rng = Random(region)
    image = Image.new("RGB", (200, 100), sky)
    d = ImageDraw.Draw(image)
    blend = tuple(zip(ImageColor.getrgb(sky), ImageColor.getrgb(paper)))
    for y in range(0, 65, 5):
        d.rectangle((0,y,199,y+4),tuple(a+(b-a)*y//100 for a,b in blend))
    d.ellipse((145, 9, 169, 33), "#fff3bd")
    for x,y in ((4,18),(57,8),(116,29),(176,13)):
        for dx,dy,w in ((0,0,34),(5,-2,22),(10,-5,11)):
            d.rectangle((x+dx,y+dy,x+dx+w,y+1),paper)
    for x in range(-20,210,25):
        top = rng.randint(16 if region=="sinnoh" else 33,52)
        d.polygon([(x-30,69),(x,top),(x+31,69)],distant)
        if region=="sinnoh":
            d.polygon([(x-10,top+12),(x,top),(x+10,top+12),(x+4,top+9),(x,top+14),(x-5,top+8)],"white")
    if region == "unova":
        for x in range(0,200,13):
            top = rng.randrange(17,52)
            d.rectangle((x,top,x+10,70),distant)
            d.line((x+5,top-6,x+5,top),distant)
            for y in range(top+3,65,5):
                d.rectangle((x+2,y,x+4,y+1),rng.choice([accent,sky,"#ffd581"]))
    elif region == "johto":
        for i in range(4):
            y = 22+i*11
            d.rectangle((29-i,y,41+i,y+12),"#773b4a")
            d.rectangle((33,y,37,y+10),"#ffdb83")
            d.polygon([(22-i*2,y+4),(35,y-4),(48+i*2,y+4)],"#472942")
    else:
        for x in range(-2,210,7):
            h = rng.randrange(41,59)
            d.polygon([(x-9,69),(x,h),(x+10,69)],"#236262" if region!="sinnoh" else "#415783")
        if region=="hoenn":
            d.rectangle((30,30,37,65),"#fff9e7")
            for y in (34,45,56):
                d.rectangle((30,y,37,y+4),"#ed594d")
            d.polygon([(27,30),(34,23),(40,30)],"#9b393f")
    d.rectangle((0,65,199,99),ground)
    for _ in range(104):
        x,y=rng.randrange(200),rng.randrange(70,99)
        d.line((x,y,x+rng.randrange(2,9),y),rng.choice([paper,accent]))
    return image.resize(size, Image.Resampling.NEAREST)


def regional_menu(region, page, pages, user_name):
    shell, accent, paper, *_ = REGIONAL[region]
    title, items = pages[page]
    canvas = Image.new("RGB",(800,500),shell)
    d = ImageDraw.Draw(canvas)
    font = ImageFont.load_default
    # Later campaigns put the controls on the right, like a second screen.
    reverse = region in ("johto","unova")
    grid = region in ("johto","sinnoh")
    angular = region in ("hoenn","unova")
    x, left = (463, 20) if reverse else (20,357)
    d.text((24,15),region.upper(),font=font(size=32),fill=accent)
    d.text((24,55),str(user_name)[:26],font=font(size=19),fill="white")
    d.text((693,28),title.upper(),font=font(size=26),fill="white",anchor="ra")
    for i in range(len(pages)):
        d.rectangle((570+i*43,65,608+i*43,70),accent if i==page else "#718193")
    canvas.paste(panorama(region,(423,263)),(left,98))
    d.rectangle((left,361,left+422,405),paper)
    for i,(_,label,_) in enumerate(items):
        wide = grid and i==len(items)-1 and len(items)%2
        w = 153 if grid and not wide else 317
        h = (96 if len(items)==5 else 149) if grid else (53 if len(items)==5 else 70)
        a = x+(i%2)*164 if grid else x
        b = 98+(i//2 if grid else i)*(h+10)
        if angular:
            cut = 14 if region=="unova" else 25
            d.polygon([(a+cut,b),(a+w,b),(a+w-cut,b+h),(a,b+h)],paper)
            d.polygon([(a+cut,b),(a+cut+8,b),(a+8,b+h),(a,b+h)],accent)
        else:
            d.rounded_rectangle((a,b,a+w,b+h),5 if region=="kanto" else 20,paper)
        if grid:
            d.rounded_rectangle((a+w//2-17,b+15,a+w//2+17,b+23),4,shell)
        else:
            d.text((a+42,b+h//2),f"{i+1:02}",font=font(size=17),anchor="mm",fill=shell)
        d.text((a+w//2 if grid else a+78,b+h//2+(7 if grid else 0)),label.upper(),
               font=font(size=19 if grid else 22),anchor="mm" if grid else "lm",fill=shell)
    d.rounded_rectangle((20,419,780,484),12,paper)
    d.text((42,451),f"{page+1} / {len(pages)}    PREV   /   NEXT",font=font(size=18),anchor="lm",fill=shell)
    return canvas, left+211


BATTLE_STYLES = {"gb": "Monochrome", "gbc": "Limited color", "gba": "Full color", "ds": "Wide landscape"}


def battle_style(value):
    return value if isinstance(value,str) and value in BATTLE_STYLES else "gba"


def finish_card(canvas, style):
    if style == "gb":
        return canvas.convert("L").point(lambda x: round(x / 85) * 85).convert("RGB")
    if style == "gbc":
        return canvas.quantize(colors=32, dither=Image.Dither.NONE).convert("RGB")
    if style == "ds":
        ImageDraw.Draw(canvas).rounded_rectangle((0,0,799,449),12,outline="#25324b",width=5)
    return canvas


def sparkle(draw, x, y):
    for r, color in ((13, "#392a25"), (9, "#ffcf26")):
        q = r // 3
        draw.polygon([(x,y-r),(x+q,y-q),(x+r,y),(x+q,y+q),
                      (x,y+r),(x-q,y+q),(x-r,y),(x-q,y-q)],color)


def battlefield(style, types):
    """Use the first terrain affinity of the opponent's original type pair."""
    affinity = {"water":"hoenn", "ice":"sinnoh", "rock":"sinnoh", "ground":"johto",
                "fire":"johto", "psychic":"johto", "ghost":"unova", "dark":"unova",
                "steel":"unova", "electric":"unova", "grass":"kanto", "bug":"kanto"}
    region = next((affinity[t] for t in types if t in affinity), "kanto")
    canvas = Image.new("RGB", (800,450), "#fcf9ea")
    d = ImageDraw.Draw(canvas)
    if style == "ds":
        canvas.paste(panorama(region,(800,390)))
    elif style == "gba":
        # Layered distant hills and a bright, open arena.
        _, _, paper, sky, far, ground = REGIONAL[region]
        d.rectangle((0,0,800,390),ground)
        blend = tuple(zip(ImageColor.getrgb(sky), ImageColor.getrgb(paper)))
        for y in range(0,195,9):
            d.rectangle((0,y,799,y+8),tuple(a+(b-a)*y//245 for a,b in blend))
        for x,y in ((365,60),(695,109),(248,131)):
            for dx,dy,w in ((0,0,96),(16,-6,60),(28,-12,32)):
                d.rectangle((x+dx,y+dy,x+dx+w,y+6),paper)
        for x in range(-100,850,110):
            d.ellipse((x,138+x%45,x+190,238),far)
            d.rectangle((x,190,x+135,241),far)
        water = region == "hoenn"
        for y in range(252,389,17):
            for x in range(y%57,800,103):
                if water:
                    d.line((x,y,x+23,y),paper,width=3)
                else:
                    d.line((x,y-5,x+6,y,x+10,y-8,x+14,y),far,width=3)
    else:
        for y in range(0,390,12):
            d.line((0,y,800,y),"#cfcfcf" if style=="gb" else "#bbcd9c",width=2)
    for x,y,w,h in ((599,222,142,32),(206,341,172,41)):
        for inset, color in ((0,"#243847"),(4,"#6e9066"),(10,"#bfdf89")):
            if style=="ds":
                color = ("#15304c" if inset==0 else "#7693a8" if inset==4 else "#c9dfec")
            d.ellipse((x-w+inset,y-h+inset,x+w-inset,y+h-inset),color)
        d.ellipse((x-w//2,y-9,x+w//2,y+12),"#647985" if style=="ds" else "#819f62")
    return canvas
