"""Original CPU-rendered editorial graphics. No hosted generation or new packages."""
import math
import json
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

WIDTH, HEIGHT = 1920, 1080
KINDS = {"editorial_evidence", "editorial_collage", "editorial_chart", "editorial_map"}
PAPER, INK, ACCENT = "#f3efe5", "#202421", "#f3df35"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


@lru_cache(maxsize=96)
def font(size, bold=False):
    return ImageFont.truetype(str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


def eased(x):
    x = max(0.0, min(1.0, x))
    return x*x*(3-2*x)


def fit(draw, value, x, y, width, size=48, bold=False, color=INK, minimum=24):
    value = str(value)
    if not value or "\n" in value or "\r" in value:
        raise ValueError("Use nonempty, single-line editorial text")
    if not (72 <= x < WIDTH-72 and 72 <= y < HEIGHT-72 and x+width <= WIDTH-72):
        raise ValueError("Editorial text box outside safe area")
    for s in range(size, minimum-1, -1):
        f = font(s, bold)
        box = draw.textbbox((x, y), value, font=f, anchor="lt")
        if box[2] <= x+width and box[3] <= HEIGHT-72:
            draw.text((x, y), value, font=f, fill=color, anchor="lt")
            return box
    raise ValueError(f"Editorial text too long for its box: {value!r}")


def validate_spec(s):
    if s["kind"] not in KINDS:
        raise ValueError("Unknown editorial kind")
    for key in ("title", "attribution"):
        if not isinstance(s.get(key), str) or not s[key].strip():
            raise ValueError(f"Editorial scene needs {key}")
    k = s["kind"]
    if k == "editorial_evidence":
        if s.get("evidence_type") not in {"EXCERPT", "PARAPHRASE", "TEST EXAMPLE"}:
            raise ValueError("Label evidence as EXCERPT, PARAPHRASE or TEST EXAMPLE")
        lines = s.get("lines", [])
        if not isinstance(lines, list) or not 1 <= len(lines) <= 6 or not all(isinstance(x,str) and x.strip() for x in lines):
            raise ValueError("Evidence needs 1-6 short lines")
        if type(s.get("highlight_line")) is not int or not 0 <= s["highlight_line"] < len(lines):
            raise ValueError("Invalid highlight_line")
    elif k == "editorial_collage":
        images = s.get("images", [])
        if not isinstance(images, list) or not 1 <= len(images) <= 3:
            raise ValueError("Collage needs 1-3 licensed stills or transparent cutouts")
        if any(not isinstance(i,dict) or not i.get("media") or not i.get("caption") for i in images):
            raise ValueError("Every collage image needs a media key and caption")
        if len({i["media"] for i in images}) != len(images):
            raise ValueError("Duplicate collage media key")
    elif k == "editorial_chart":
        rows = s.get("rows", [])
        if not isinstance(rows,list) or not 1 <= len(rows) <= 5 or not s.get("unit"):
            raise ValueError("Chart needs 1-5 rows and unit")
        for r in rows:
            if not isinstance(r,dict) or not r.get("label") or type(r.get("value")) not in (int,float) or not math.isfinite(r["value"]) or r["value"] < 0:
                raise ValueError("Chart values must be finite nonnegative numbers with labels")
        if max(r["value"] for r in rows) <= 0:
            raise ValueError("Chart requires at least one positive value")
    else:
        def point(p):
            return isinstance(p,(list,tuple)) and len(p)==2 and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in p)
        if s.get("map_label") not in {"SCHEMATIC", "SOURCE MAP"} or not s.get("paths"):
            raise ValueError("Map needs labeled sourced geometry or a schematic")
        for path in s["paths"]:
            if len(path)<2 or not all(point(p) for p in path):
                raise ValueError("Map paths use normalized [0,1] coordinate pairs")
        if not all(point(m.get("xy")) and m.get("label") for m in s.get("markers",[])):
            raise ValueError("Map markers need normalized positions and labels")


def validate_pacing(plan):
    if plan.get("style") != "vox-editorial":
        return
    fps = plan["fps"]
    seen = set()
    for i,s in enumerate(plan["scenes"]):
        key = json.dumps({k:v for k,v in s.items() if k not in {"id","start_frame","frames","transition_frames","section","footer"}}, sort_keys=True)
        if key in seen:
            raise ValueError(f"Duplicate editorial scene content: {s['id']}")
        seen.add(key)
        if s["frames"] > 7*fps or (i != len(plan["scenes"])-1 and s["frames"] < 5*fps):
            raise ValueError(f"Vox editorial pacing: {s['id']} must be 5-7 seconds (final shot may be shorter)")


class EditorialScene:
    def __init__(self, spec, media, fps):
        validate_spec(spec)
        self.spec, self.fps, self.video = spec, fps, None
        self.images = []
        for item in spec.get("images",[]) if spec["kind"] == "editorial_collage" else []:
            with Image.open(media[item["media"]]) as src:
                photo = ImageOps.exif_transpose(src).convert("RGBA")
            photo.thumbnail((1400,1000), Image.Resampling.LANCZOS)
            self.images.append(photo)
        if self.images:
            w=(1640-(len(self.images)-1)*28)//len(self.images)
            for i,photo in enumerate(self.images):
                panel=Image.new("RGBA",(w,510),"#d7d1c1")
                tile=ImageOps.contain(photo,(w-30,480),Image.Resampling.LANCZOS)
                panel.alpha_composite(tile,((w-tile.width)//2,(510-tile.height)//2))
                self.images[i]=panel.convert("RGB")
        self.base = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
        d = ImageDraw.Draw(self.base)
        d.rectangle((0,0,WIDTH,18), fill=ACCENT)
        d.line((90,944,1830,944),fill=INK,width=2)
        fit(d, spec.get("kicker", "EDITORIAL / EXPLAINER"),90,76,1740,26,True,minimum=18)
        fit(d, spec["title"],90,129,1740,76,True,minimum=42)
        fit(d, spec["attribution"],90,968,1740,23,minimum=16)
        # Verify static content early (and all late-revealed text on the final frame).
        self.frame(max(0,spec["frames"]-1),None)

    def frame(self, index, samples):
        s = self.spec
        t = index / self.fps
        p = index / max(1,s["frames"]-1)
        canvas = self.base.copy()
        d = ImageDraw.Draw(canvas)
        if s["kind"] == "editorial_evidence":
            d.rectangle((196,278,1742,865), fill="#d9d4c8")
            d.rectangle((174,254,1718,842), fill="#fffdf6", outline=INK,width=2)
            fit(d,s["evidence_type"],230,286,1350,25,True,minimum=18)
            d.line((230,334,1660,334),fill=INK,width=2)
            for i,line in enumerate(s["lines"]):
                y=366+i*67
                if i == s["highlight_line"]:
                    q=eased((t-0.8)/0.85)
                    if q>0:
                        d.rectangle((223,y-5,223+int(1410*q),y+51),fill=ACCENT)
                fit(d,line,240,y,1390,40,False,minimum=27)
        elif s["kind"] == "editorial_collage":
            n=len(self.images)
            w=(1640-(n-1)*28)//n
            h=510
            for i,(photo,item) in enumerate(zip(self.images,s["images"])):
                q=eased((t-i*0.24)/0.62)
                if q <= 0 and i>0:
                    continue
                x=140+i*(w+28)
                y=300+round(66*(1-q))-round(12*p)
                d.rectangle((x+8,y+8,x+w+8,y+h+8),fill="#c3bdaf")
                canvas.paste(photo,(x,y))
                d.rectangle((x,y,x+w,y+h),outline=INK,width=3)
                fit(d,item["caption"],x+5,y+h+25,w-10,32,True,minimum=19)
        elif s["kind"] == "editorial_chart":
            rows=s["rows"]
            top=300
            step= min(140,560//len(rows))
            maximum=max(r["value"] for r in rows)
            d.line((585,275,585,top+step*len(rows)), fill=INK,width=3)
            for i,row in enumerate(rows):
                y=top+i*step
                q=eased((t-0.2-i*0.13)/1.1)
                fit(d,row["label"],120,y+10,435,38,True,minimum=23)
                end=585+round(920*row["value"]/maximum*q)
                if end>585:
                    d.rectangle((585,y,end,y+54),fill=ACCENT if i==0 else "#707d77")
                if q>=0.995:
                    fit(d,f"{row['value']:g} {s['unit']}",end+20,y+9,1820-end-20,35,True,minimum=20)
        else:
            x0,y0,x1,y1=130,260,1790,878
            d.rectangle((x0,y0,x1,y1),fill="#e1ddd1",outline=INK,width=2)
            for x in range(x0+50,x1,90):
                d.line((x,y0,x,y1),fill="#cec9bd")
            for y in range(y0+50,y1,90):
                d.line((x0,y,x1,y),fill="#cec9bd")
            def xy(v):
                return (round(x0+v[0]*(x1-x0)),round(y0+v[1]*(y1-y0)))
            for i,path in enumerate(s["paths"]):
                pts=[xy(v) for v in path]
                d.line(pts, fill="#8a9288", width=4,joint="curve")
                q=eased((t-0.25-i*0.18)/1.4)
                n=len(pts)-1
                v=q*n
                j=min(n-1,int(v))
                a,b=pts[j],pts[j+1]
                tip=tuple(round(a[k]+(b[k]-a[k])*(v-j)) for k in (0,1))
                if q>0:
                    d.line(pts[:j+1]+[tip],fill=INK,width=8,joint="curve")
            for i,m in enumerate(s.get("markers",[])):
                if t>=1.0+i*0.3:
                    x,y=xy(m["xy"])
                    d.ellipse((x-12,y-12,x+12,y+12),fill=ACCENT,outline=INK,width=3)
                    lx=max(x0+10,min(x+20,x1-350))
                    ly=max(y0+10,min(y-40,y1-45))
                    fit(d,m["label"],lx,ly,330,26,True,minimum=18)
            fit(d,s["map_label"],145,894,1600,24,True,minimum=18)
        return canvas
