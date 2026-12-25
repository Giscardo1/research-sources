"""Editable PowerPoint rebuilt from a lecture. Usage: presentation.py OUTDIR   (after lecture.py and images.py)
Real text, native tables, speech in the notes, a click for every element that appeared later in the video.
Pictures are never embedded: a dashed box names the file in images/. charts.json (values read, not guessed) gives
native charts: {"7": {"figure": 1, "kind": "bars|lines|pie", "categories": [...], "series": {"name": [...]}}}."""
import json, os, re, sys
import cv2, numpy as np
from lxml import etree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from language import IT
from structure import background_color
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt
clock = lambda t: (f"{int(t) // 3600}:" if t >= 3600 else "") + f"{int(t) % 3600 // 60:02d}:{int(t) % 60:02d}"
NS = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'


def rgb(b): return RGBColor(*(int(x) for x in np.clip(b[::-1], 0, 255)))
def brightness(b): return float(.114 * b[0] + .587 * b[1] + .299 * b[2])


def colors(im, st, lines):
    """Background, header band and text colours sampled from the slide, with readable contrast guaranteed."""
    H, W = im.shape[:2]; background = background_color(im)
    upper = np.median(im[:int(.05 * H)].reshape(-1, 3), 0); band = None
    if np.abs(upper - background).max() > 40 and st["title_lines"]:
        k = max(3, W // 50); r = np.median(np.concatenate([im[:, :k], im[:, -k:]], axis=1), axis=1); y = next((y for y in range(int(.04 * H), int(.35 * H)) if np.abs(r[y] - upper).max() > 40 and np.abs(r[y + 2].astype(float) - r[y - 3]).max() > 30 and np.abs(r[min(H - 1, y + 6)] - background).max() < 40), 0)   # a sharp edge, not a gradient
        if y: band = (upper, y / H)
    def text(idx, ground):
        px = []
        for i in idx[:6]:
            l = lines[i]; z = im[int(l["y"] * H):int((l["y"] + l["h"]) * H), int(l["x"] * W):int((l["x"] + l["w"]) * W)].reshape(-1, 3).astype(float)
            if len(z): px.append(z[np.argsort(-np.abs(z - ground).sum(1))[:max(1, len(z) // 25)]].mean(0))
        c = np.median(px, 0) if px else None
        if c is not None and c.max() - c.min() < 22: c = None   # a neutral grey is black or white text softened by the video
        return c if c is not None and abs(brightness(c) - brightness(ground)) > 90 else np.array([25, 25, 25.]) if brightness(ground) > 128 else np.array([245, 245, 245.])
    body = [i for p in st["points"] for i in p["lines"]] + st["table_lines"]
    return background, band, text(st["title_lines"], band[0] if band else background), text(body, background)


def animations(slide, steps):
    """passi = [[(shape_id, paragraph or None), ...], ...]: one click each, effect "appear"."""
    if not steps: return
    k = [2]
    def nid(): k[0] += 1; return k[0]
    par = ""
    for g in steps:
        eff = ""
        for j, (sid, pg) in enumerate(g):
            tgt = f'<p:spTgt spid="{sid}"/>' if pg is None else f'<p:spTgt spid="{sid}"><p:txEl><p:pRg st="{pg}" end="{pg}"/></p:txEl></p:spTgt>'
            eff += f'<p:par><p:cTn id="{nid()}" presetID="1" presetClass="entr" presetSubtype="0" fill="hold" {"grpId=" + chr(34) + "0" + chr(34) if pg is not None else ""} nodeType="{"clickEffect" if j == 0 else "withEffect"}"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst><p:set><p:cBhvr><p:cTn id="{nid()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn><p:tgtEl>{tgt}</p:tgtEl><p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set></p:childTnLst></p:cTn></p:par>'
        par += f'<p:par><p:cTn id="{nid()}" fill="hold"><p:stCondLst><p:cond delay="indefinite"/></p:stCondLst><p:childTnLst><p:par><p:cTn id="{nid()}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>{eff}</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>'
    bld = "".join(f'<p:bldP spid="{s}" grpId="0" build="p"/>' for s in sorted({s for g in steps for s, pg in g if pg is not None}))
    x = f'<p:timing {NS}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{par}</p:childTnLst></p:cTn><p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst><p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq></p:childTnLst></p:cTn></p:par></p:tnLst>{"<p:bldLst>" + bld + "</p:bldLst>" if bld else ""}</p:timing>'
    slide._element.append(etree.fromstring(x))


def columns(points):
    """Groups of points that form separate text blocks: side-by-side columns, or blocks far apart."""
    G = []
    for p in sorted(points, key=lambda p: (p["y"], p["x"])):
        for g in G:
            x0, x1 = min(q["x"] for q in g), max(q["x"] + q["w"] for q in g)
            if p["x"] < x1 and p["x"] + p["w"] > x0 and (abs(p["x"] - x0) < .12) and p["y"] - max(q["y1"] for q in g) < .16: g.append(p); break
        else: G.append([p])
    return G


def main(d):
    L = json.load(open(d + "/lecture.json")); chart = json.load(open(d + "/charts.json")) if os.path.exists(d + "/charts.json") else {}
    P = Presentation(); im0 = cv2.imread(f"{d}/slide_{L['slide'][0]['n']:02d}.png"); wide = im0.shape[1] / im0.shape[0] > 1.55
    P.slide_width, P.slide_height = (Emu(12192000), Emu(6858000)) if wide else (Emu(9144000), Emu(6858000)); SW, SH = P.slide_width, P.slide_height; lost = 0
    X, Y = lambda v: Emu(int(v * SW)), lambda v: Emu(int(v * SH))
    for s in L["slide"]:
        st = s["structure"]; R = s["lines"]; im = cv2.imread(f"{d}/slide_{s['n']:02d}.png"); sl = P.slides.add_slide(P.slide_layouts[5]); ground, band, ct, cc = colors(im, st, R)
        sl.background.fill.solid(); sl.background.fill.fore_color.rgb = rgb(ground); where = {}
        if band:
            b = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, SW, Y(band[1])); b.fill.solid(); b.fill.fore_color.rgb = rgb(band[0]); b.line.fill.background(); b.shadow.inherit = False; b.name = "Title band"; sl.shapes._spTree.remove(b._element); sl.shapes._spTree.insert(2, b._element)
        t = sl.shapes.title; t.text = st["title"] or ""
        if st["title_lines"]:
            q = [R[i] for i in st["title_lines"]]; y0 = min(l["y"] for l in q); y1 = max(l["y"] + l["h"] for l in q); x0 = min(l["x"] for l in q)
            f = t.text_frame; f.word_wrap = True; f.vertical_anchor = MSO_ANCHOR.MIDDLE; f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0; center = abs(x0 + max(l["x"] + l["w"] for l in q) - 1) < .06 and x0 > .08
            t.left, t.top, t.width, t.height = (X(.05), Y(max(0, y0 - .01)), X(.9), Y(y1 - y0 + .02)) if center else (X(x0), Y(max(0, y0 - .01)), X(.97 - x0), Y(y1 - y0 + .02))
            body = np.median([l["h"] for l in q]) * SH / 12700 * .72; length = max(1, len(st["title"])) / max(1, len(q)); body = min(body, 1.85 * t.width / 12700 / length)
            for p in f.paragraphs:
                p.alignment = 2 if center else 1
                for r in p.runs: r.font.size = Pt(max(14, round(body))); r.font.bold = True; r.font.color.rgb = rgb(ct)
            for i in st["title_lines"]: where[i] = (t.shape_id, None)
        else: t._element.getparent().remove(t._element)
        # axis titles written vertically: turned boxes, sized on their width
        prop = im.shape[1] / im.shape[0]; horizontal = []
        for p in st["points"]:
            hp = p["y1"] - p["y"]
            if len(p["lines"]) == 1 and hp > 1.6 * p["w"] * prop and len(p["t"]) > 2:
                box_w, box_h = hp * SH * 1.15, p["w"] * SW * 1.2; cx, cy = (p["x"] + p["w"] / 2) * SW, (p["y"] + hp / 2) * SH
                b = sl.shapes.add_textbox(Emu(int(cx - box_w / 2)), Emu(int(cy - box_h / 2)), Emu(int(box_w)), Emu(int(box_h))); b.rotation = 270; b.name = "Vertical text"; f = b.text_frame; f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0; f.text = p["t"]; r = f.paragraphs[0].runs[0]; r.font.size = Pt(max(8, min(24, round(p["w"] * SW / 12700 * .7)))); r.font.color.rgb = rgb(cc)
                for i in p["lines"]: where[i] = (b.shape_id, None)
            else: horizontal.append(p)
        for g in columns(horizontal):
            x0 = min(p["x"] for p in g); x1 = max(max(R[i]["x"] + R[i]["w"] for i in p["lines"]) for p in g); y0, y1 = g[0]["y"], max(p["y1"] for p in g); seg = any(p["mark"] for p in g); ind = .028 if seg else 0
            b = sl.shapes.add_textbox(X(max(0, x0 - ind)), Y(max(0, y0 - .006)), X(min(1 - max(0, x0 - ind), (x1 - x0) * 1.06 + ind + .02)), Y(y1 - y0 + .015)); b.name = "Testo"; f = b.text_frame; f.word_wrap = True; f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
            body = float(np.median([p["h"] for p in g])) * SH / 12700 * .70
            for k, p in enumerate(g):
                a = f.paragraphs[0] if k == 0 else f.add_paragraph(); r = a.add_run(); r.text = p["t"]; r.font.size = Pt(max(9, min(40, round(body)))); r.font.color.rgb = rgb(cc); pr = a._p.get_or_add_pPr()
                if p["mark"]:
                    m = int(ind * SW); pr.set("marL", str(m * (1 + p["level"]))); pr.set("indent", str(-m)); pr.set("lvl", str(p["level"]))
                    if re.match(r"\d{1,2}[.)]\s", p["t"]):   # numbered list: real automatic numbering starting at that number
                        r.text = re.sub(r"^\d{1,2}[.)]\s*", "", p["t"]); bw = etree.SubElement(pr, qn("a:buFont")); bw.set("typeface", "+mj-lt"); bw = etree.SubElement(pr, qn("a:buAutoNum")); bw.set("type", "arabicPeriod"); bw.set("startAt", re.match(r"\d+", p["t"])[0])
                        continues = False
                    else: continues = True
                if p["mark"] and continues:
                    bu = etree.SubElement(pr, qn("a:buFont")); bu.set("typeface", "Arial"); etree.SubElement(pr, qn("a:buChar")).set("char", "•" if p["level"] == 0 else "–")
                if k: a.space_before = Pt(max(0, min(30, (p["y"] - g[k - 1]["y1"]) * SH / 12700 * .8)))
                for i in p["lines"]: where[i] = (b.shape_id, k)
        if st["table"]:
            c = st["table"]; q = [R[i] for i in st["table_lines"]]; x0 = min(l["x"] for l in q); y0 = min(l["y"] for l in q); x1 = max(l["x"] + l["w"] for l in q); y1 = max(l["y"] + l["h"] for l in q)
            gf = sl.shapes.add_table(len(c), len(c[0]), X(x0 - .01), Y(y0 - .01), X(min(.98, x1 + .02) - x0 + .01), Y(y1 - y0 + .02)); body = float(np.median([l["h"] for l in q])) * SH / 12700 * .6
            weight = [max(.6, min(3.2, max(np.sqrt(max(len(r[j]) for r in c) / 8), max((len(w) for r in c for w in r[j].split()), default=1) / 7))) for j in range(len(c[0]))]; total_w = gf.width
            for j, v in enumerate(weight): gf.table.columns[j].width = Emu(int(total_w * v / sum(weight)))
            for i, row in enumerate(c):
                for j, v in enumerate(row):
                    e = gf.table.cell(i, j); e.text = v; e.margin_top = e.margin_bottom = Pt(1); e.margin_left = e.margin_right = Pt(4)
                    for p in e.text_frame.paragraphs:
                        for r in p.runs: r.font.size = Pt(max(8, min(28, round(body))))
            for i in st["table_lines"]: where[i] = (gf.shape_id, None)
        for k, fg in enumerate(st["figures"], 1):
            g = chart.get(str(s["n"]))
            if g and g.get("figure", 1) == k:
                cd = CategoryChartData(); cd.categories = g["categories"]; [cd.add_series(n, v) for n, v in g["series"].items()]
                sh = sl.shapes.add_chart({"bars": XL_CHART_TYPE.COLUMN_CLUSTERED, "lines": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE}[g["kind"]], X(fg["x"]), Y(fg["y"]), X(fg["w"]), Y(fg["h"]), cd); sh.chart.has_legend = len(g["series"]) > 1 or g["kind"] == "pie"
            else:
                sh = sl.shapes.add_textbox(X(fg["x"]), Y(fg["y"]), X(fg["w"]), Y(fg["h"])); sh.fill.background(); sh.line.color.rgb = rgb(cc); sh.line.width = Pt(1); sh.line.dash_style = MSO_LINE.DASH; f = sh.text_frame; f.word_wrap = True; f.auto_size = MSO_AUTO_SIZE.NONE; f.vertical_anchor = MSO_ANCHOR.MIDDLE; f.text = ("Immagine" if IT() else "Picture") + f": images/{fg.get('file', '')}"; f.paragraphs[0].runs[0].font.size = Pt(11); f.paragraphs[0].runs[0].font.color.rgb = rgb(cc)
            sh.name = f"Figure {k}"; sh._element.xpath(".//p:cNvPr")[0].set("descr", s["description"] or "; ".join(fg["labels"])[:240] or "figure")
            for i, l in enumerate(R):
                if i not in where and fg["x"] <= l["x"] + l["w"] / 2 <= fg["x"] + fg["w"] and fg["y"] <= l["y"] + l["h"] / 2 <= fg["y"] + fg["h"]: where[i] = (sh.shape_id, None)
        steps, shown = [], set()
        for k, p in enumerate(s["steps"]):
            g = []
            for i in p["lines"]:
                v = where.get(i)
                if v and v not in shown: shown.add(v); g.append(v)
            if k and g: steps.append(g)
        animations(sl, steps)
        note = [(f"Minuti {clock(s['t0'])}–{clock(s['t1'])} del video. Slide ricostruita: il contenuto resta dell'autore." if IT() else f"Minutes {clock(s['t0'])}–{clock(s['t1'])} of the video. Rebuilt slide: the content belongs to its author.")] + ([("Testo dentro le figure: " if IT() else "Text inside the figures: ") + f"{'; '.join(x for fg in st['figures'] for x in fg['labels'])}"] if any(fg["labels"] for fg in st["figures"]) else []) + ([s["description"]] if s["description"] else []) + [" ".join(g["text"] for g in s["voice"])]
        sl.notes_slide.notes_text_frame.text = "\n\n".join(x for x in note if x)
    n = d + "/" + re.sub(r"\s+", " ", re.sub(r"[^\w .-]", " ", L["title"]))[:80].strip() + ".pptx"; P.core_properties.title = L["title"]; P.save(n); print(n, len(L["slide"]), "slides")


if __name__ == "__main__": main(sys.argv[1])
