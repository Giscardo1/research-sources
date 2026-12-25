"""A recording without slides (interview, podcast, talk, vertical video): voice with minutes and, for a video, some frames."""
import difflib
import html
import json
import os
import re
import subprocess
import sys

from common import PY, VIDEO, L, clock, plain, save

TIME = re.compile(r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})[^\n]*")   # the line of times of a subtitle


def paragraphs(seg):
    """Sentences grouped in paragraphs of about 90 words, broken at pauses when possible."""
    out, cur, n = [], [], 0
    for i, g in enumerate(seg):
        cur.append(g)
        n += len(g["text"].split())
        pause = i + 1 < len(seg) and seg[i + 1]["t0"] - g["t1"] > 1.2
        if g["text"][-1:] in ".?!" and (n > 90 or n > 45 and pause) or n > 160:
            out.append(cur)
            cur, n = [], 0
    return out + ([cur] if cur else [])


def by_voice(seg, who):
    """The sentences of a transcript with the voice that says each: [{t0, t1, text, voice}]; voice is 1, 2, 3... in order of
    appearance, or None when the voices are not told apart. who: [(start, end, voice)] as the voice model gives it.
    A sentence said by two voices is cut where the voice changes; one or two words that go to another voice for an instant
    in the middle of a sentence are not a change."""
    plain_ = [dict(t0=g["t0"], t1=g["t1"], text=g["text"], voice=None) for g in seg]
    W = [(k, w[0], w[1], w[2]) for k, g in enumerate(seg) for w in (g.get("words") or [[g["t0"], g["t1"], " " + g["text"], 1]])]
    if not W or len({v for _, _, v in who}) < 2:
        return plain_

    def voice(a, b):   # the voice that holds the middle of the word, or the nearest one
        m = (a + b) / 2
        return min(who, key=lambda x: 0 if x[0] <= m <= x[1] else min(abs(x[0] - m), abs(x[1] - m)))[2]
    V = [voice(a, b) for _, a, b, _ in W]
    ends = lambda i: W[i][3].rstrip()[-1:] in ".?!…"
    i = 0
    while i < len(V):
        j = i
        while j < len(V) and V[j] == V[i]:
            j += 1
        if 0 < i and j < len(V) and V[i - 1] == V[j] and j - i <= 2 and W[j - 1][2] - W[i][1] < .7 and not (ends(i - 1) and ends(j - 1)):
            V[i:j] = [V[i - 1]] * (j - i)   # a short answer ("Sì.") is a sentence of its own and stays
        i = j
    order = {}
    for v in V:
        order.setdefault(v, len(order) + 1)
    if len(order) < 2:
        return plain_
    out = []
    for (k, a, b, w), v in zip(W, V):
        if out and out[-1]["k"] == k and out[-1]["voice"] == order[v]:
            out[-1].update(t1=b, text=out[-1]["text"] + w)
        else:
            out.append(dict(t0=a, t1=b, text=w, voice=order[v], k=k))
    return [dict(t0=x["t0"], t1=x["t1"], text=x["text"].strip(), voice=x["voice"]) for x in out]


def _stamp(t, sep):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d}{sep}{ms % 1000:03d}"


def subtitles(S, kind="srt"):
    """The sentences as subtitles (.srt or .vtt), with the voice when it is known: for the programs of qualitative analysis
    (MAXQDA, ATLAS.ti, NVivo take them with their times) and for any player."""
    who = lambda s: f"{L('Voce', 'Speaker')} {s['voice']}" if s.get("voice") else ""
    if kind == "vtt":
        return "WEBVTT\n\n" + "\n".join(f"{_stamp(s['t0'], '.')} --> {_stamp(s['t1'], '.')}\n" + (f"<v {who(s)}>" if who(s) else "") + s["text"] + "\n" for s in S)
    return "\n".join(f"{i}\n{_stamp(s['t0'], ',')} --> {_stamp(s['t1'], ',')}\n" + (who(s) + ": " if who(s) else "") + s["text"] + "\n" for i, s in enumerate(S, 1))


def _secs(x):
    p = re.split(r"[:.,]", x)
    return (int(p[-4]) * 3600 if len(p) > 3 else 0) + int(p[-3]) * 60 + int(p[-2]) + int(p[-1].ljust(3, "0")) / 1000


def cues(text):
    """[(start, end, words)] of a .vtt or .srt file. The captions that a site makes by machine repeat each line while the
    next one is written: a line is read once."""
    text = text.replace("\r", "")
    M, out, last = list(TIME.finditer(text)), [], None
    for i, m in enumerate(M):
        body = re.sub(r"\n\s*\n\d+\s*$", "\n", text[m.end():M[i + 1].start() if i + 1 < len(M) else len(text)])   # without the number of the next subtitle
        lines = []
        for ln in body.split("\n"):
            ln = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", "", ln))).strip()
            if ln and ln != last:
                lines.append(ln)
                last = ln
        if lines:
            out.append((_secs(m[1]), _secs(m[2]), " ".join(lines)))
    return out


def second_reading(words, caps):
    """[(seconds, heard, written)] where the captions write another word than the one heard: names, drugs and numbers are the
    usual cases. Words that only one of the two has are left out: captions shorten the speech, and the voice has its fillers."""
    return _compare(words, caps)[0]


def frames(f, folder, at_most=16):
    """Pictures at the changes of scene, named with their minute."""
    ff = subprocess.run([PY, "-c", "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())"], capture_output=True, text=True).stdout.strip()
    r = subprocess.run([ff, "-hide_banner", "-i", f, "-vf", "select='gt(scene,0.25)',showinfo", "-an", "-f", "null", "-"], capture_output=True, text=True).stderr
    if "Video:" not in r:
        return []
    T = [0.5] + [float(x.split("pts_time:")[1].split()[0]) + .8 for x in r.splitlines() if "pts_time:" in x]
    T = [t for i, t in enumerate(T) if i == 0 or t - T[i - 1] > 2]
    T = T[::max(1, -(-len(T) // at_most))]
    os.makedirs(folder + "/frames", exist_ok=True)
    out = []
    for t in T:
        name = f"frames/{clock(t).replace(':', '-')}.jpg"
        subprocess.run([ff, "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", f, "-frames:v", "1", "-vf", "scale='min(1280,iw)':-2", "-q:v", "3", os.path.join(folder, name)])
        if os.path.exists(os.path.join(folder, name)):
            out.append((t, name))
    return out


def on_screen(folder, pics):
    """{picture: words written on it}, read by the slides' OCR; the captions that repeat the voice are left to the reader."""
    if not pics:
        return {}
    code = ("import sys,json,cv2\nsys.path.insert(0,sys.argv[1])\nfrom slides import read_lines\n"
            "print('@@'+json.dumps({p:list(dict.fromkeys(l['t'] for l in read_lines(cv2.imread(p)) if l['s']>=.9 and len(l['t'])>2)) for p in sys.argv[2:]}))")
    r = subprocess.run([PY, "-c", code, VIDEO, *[os.path.join(folder, n) for _, n in pics]], capture_output=True, text=True).stdout
    d = json.loads(next((x[2:] for x in r.splitlines() if x.startswith("@@")), "{}"))
    return {n: d.get(os.path.join(folder, n), []) for _, n in pics}


NUMBER = dict(zip("zero uno due tre quattro cinque sei sette otto nove dieci one two three four five six seven eight nine ten".split(), "0 1 2 3 4 5 6 7 8 9 10 1 2 3 4 5 6 7 8 9 10".split()))


def _compare(words, caps, window=300):
    """(words written otherwise [(seconds, heard, written)], words heard that the captions have too, words heard).
    Both texts are cut in words the same way, so that "l'occhio" and "300.000" are the same on the two sides, and a small
    number is the same in digits and in letters."""
    norm = lambda w: NUMBER.get(plain(w), plain(w))
    H = [(w[0], x) for w in words for x in re.findall(r"[^\W_]+", w[2])]
    C = [(a + (b - a) * k / max(1, len(t.split())), x) for a, b, t in caps for k, y in enumerate(t.split()) for x in re.findall(r"[^\W_]+", y)]
    out, same, end = [], 0, max([x[0] for x in H + C] + [0])
    for k in range(int(end // window) + 1):   # a stretch at a time: the comparison of two long texts grows with the square of their length
        h, c = [x for x in H if k * window <= x[0] < (k + 1) * window], [x for x in C if k * window <= x[0] < (k + 1) * window]
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [norm(x[1]) for x in h], [norm(x[1]) for x in c], autojunk=False).get_opcodes():
            same += i2 - i1 if tag == "equal" else 0
            if tag == "replace" and i2 - i1 <= 3 and j2 - j1 <= 3:
                a, b = " ".join(x[1] for x in h[i1:i2]), " ".join(x[1] for x in c[j1:j2])
                if max(len(a), len(b)) > 2 or a.isdigit() or b.isdigit():
                    out.append((h[i1][0], a, b))
    return out, same, len(H)


def captions(f, language=None):
    """(what they are, [(start, end, words)]) from a subtitle file beside the recording f: NAME.srt, NAME.vtt, NAME.it.vtt...
    Only a file in the language spoken, or one that does not say its language; None when there is none.
    NAME.captions.json, written when a video is downloaded, says which are a person's work and which a machine's."""
    here, stem = os.path.dirname(os.path.abspath(f)), os.path.splitext(os.path.basename(f))[0]
    kinds = {}
    try:
        with open(os.path.join(here, stem + ".captions.json"), encoding="utf-8") as h:
            kinds = json.load(h)
    except (OSError, ValueError):
        pass
    found = []
    for x in sorted(os.listdir(here)) if os.path.isdir(here) else []:
        if x.startswith(stem + ".") and x.lower().endswith((".srt", ".vtt")):
            lang = x[len(stem) + 1:].rsplit(".", 1)[0] if x.count(".") > stem.count(".") + 1 else ""
            if not lang or not language or lang.lower().startswith(language[:2].lower()):
                found.append(({"site": 0, None: 1, "machine": 2}.get(kinds.get(lang), 1), x, kinds.get(lang)))
    for _, x, kind in sorted(found):
        with open(os.path.join(here, x), encoding="utf-8", errors="replace") as h:
            cs = cues(h.read())
        if cs:
            return {"site": L("sottotitoli pubblicati con il video", "subtitles published with the video"), "machine": L("sottotitoli automatici del sito", "automatic captions of the site")}.get(kind, L("sottotitoli nel file accanto", "subtitles in the file beside it")), cs
    return None


def compared(T, f):
    """Lines for the text: where the subtitles beside the recording write another word than the one heard. [] without subtitles."""
    c = captions(f, T.get("language"))
    if not c:
        return []
    d, same, total = _compare([w for g in T["segments"] for w in g.get("words", [])], c[1])
    head = L(f"Confronto con i {c[0]}: ", f"Compared with the {c[0]}: ")
    if not total:
        return []
    if same < .5 * total:
        return [head + L("non seguono il parlato (una traduzione, o un'altra versione): non confrontati.", "they do not follow the speech (a translation, or another version): not compared.")]
    if not d:
        return [head + L("nessuna parola scritta diversamente.", "no word written otherwise.")]
    return [head + L(f"{len(d)} parole scritte diversamente. Dove contano (nomi, farmaci, numeri) riascolta prima di citare.", f"{len(d)} words written otherwise. Where they matter (names, drugs, numbers) listen again before quoting."),
            "\n".join(f"- [{clock(t)}] {L('sentito', 'heard')} «{a}» · {L('sottotitoli', 'captions')} «{b}»" for t, a, b in d[:60]) + (L("\n- …e altre", "\n- …and more") if len(d) > 60 else "")]


def who_speaks(f, work, n="auto"):
    """[(start, end, person)] from the voice models, kept in work; [] when not asked (n = 0) or not possible."""
    if str(n) == "0":
        return []
    out = f"{work}/voices_{n}.json"
    if not os.path.exists(out):
        subprocess.run([PY, os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices.py"), f, out, *([str(n)] if str(n).isdigit() else [])], stdout=sys.stdout)
    try:
        with open(out, encoding="utf-8") as h:
            return [tuple(x) for x in json.load(h)]
    except (OSError, ValueError):
        return []


def read(f, folder, info, language=None, voices="auto"):
    """text.md, speech.json and the subtitles (transcript.srt, transcript.vtt) in folder -> (ok, note)"""
    work = folder + "/_work"
    if not os.path.exists(work + "/transcript.json"):
        subprocess.run([PY, os.path.join(VIDEO, "transcribe.py"), f, work, *(["--language", language] if language else [])], stdout=sys.stdout)
    if not os.path.exists(work + "/transcript.json"):
        return False, L("trascrizione non riuscita", "transcription failed")
    with open(work + "/transcript.json", encoding="utf-8") as h:
        T = json.load(h)
    S = by_voice(T["segments"], who_speaks(f, work, voices) if T["segments"] else [])
    told, turns = len({s["voice"] for s in S if s["voice"]}), []
    for s in S:   # what one voice says in a row, then cut in paragraphs
        if turns and turns[-1][0]["voice"] == s["voice"]:
            turns[-1].append(s)
        else:
            turns.append([s])
    P = [p for t in turns for p in paragraphs(t)]
    name = lambda g: f"{L('Voce', 'Speaker')} {g[0]['voice']}" if g[0]["voice"] else ""
    pics = frames(f, folder)
    seen = on_screen(folder, pics)

    def picture(t, name):
        return [f"![{clock(t)}]({name})"] + ([L("> A schermo: ", "> On screen: ") + " · ".join(seen[name])] if seen.get(name) else [])
    unsure = sorted({w[2].strip(" .,;:?!") for g in T["segments"] for w in g.get("words", []) if w[3] < .35 and len(w[2].strip(" .,;:?!")) > 3})
    M = [f"# {info['title']}", " · ".join(filter(None, (info.get("author"), info.get("date"), info.get("length"), L("lingua ", "language ") + (T["language"] or "?"), info["input"] if info["input"].startswith("http") else os.path.basename(info["input"])))),
         (L(f"Trascrizione automatica. Le {told} voci sono distinte da un modello, non da una persona: dove ci si interrompe o si risponde con una parola l'attribuzione può sbagliare.",
            f"Automatic transcript. The {told} voices are told apart by a model, not by a person: where people interrupt each other or answer with one word the attribution can be wrong.") if told
          else L("Trascrizione automatica: chi parla non è distinto.", "Automatic transcript: speakers are not told apart."))
         + L(" Nomi, farmaci e numeri vanno riascoltati prima di citarli.", " Listen again to names, drugs and numbers before quoting them.")]
    if unsure:
        M.append(L("Parole sentite con poca sicurezza: ", "Words heard with little confidence: ") + "; ".join(unsure[:40]) + ".")
    M += compared(T, f)
    M += ["## " + L("Testo", "Text")]
    k = 0
    for g in P:
        while k < len(pics) and pics[k][0] <= g[-1]["t1"]:
            M += picture(*pics[k])
            k += 1
        M.append(f"[{clock(g[0]['t0'])}] " + (f"**{name(g)}:** " if name(g) else "") + " ".join(x["text"] for x in g))
    M += [y for x in pics[k:] for y in picture(*x)]
    if not P:
        M.append(L("(nessun parlato)", "(no speech)"))
    with open(folder + "/text.md", "w", encoding="utf-8") as h:
        h.write("\n\n".join(M) + "\n")
    for kind in ("srt", "vtt") if S else ():
        with open(f"{folder}/transcript.{kind}", "w", encoding="utf-8") as h:
            h.write(subtitles(S, kind))
    said = [dict(t=g[0]["t0"], text=(name(g) + ": " if name(g) else "") + " ".join(x["text"] for x in g), head="") for g in P] + [dict(t=t, text=" ".join(seen[n]), head="") for t, n in pics if seen.get(n)]
    save(folder + "/speech.json", sorted(said, key=lambda x: x["t"]))
    return bool(P or pics), f"{sum(len(x['text'].split()) for g in P for x in g)} {L('parole', 'words')}" + (f", {told} {L('voci', 'voices')}" if told else "") + f", {len(pics)} {L('immagini', 'pictures')}"
