"""A lecture video becomes one folder: Markdown, PowerPoint, pictures, Excel of the cited articles.
Usage: convert_video.py VIDEO|URL [--out DIR] [--language it] [--offline] [--title T] [--lang it|en]
       convert_video.py --refresh DIR [--offline] [--lang it|en]     (after writing descriptions.json or charts.json in DIR/_work)
--language is the language spoken, when known; --lang that of the labels (English, or Italian on a computer set to Italian).
Voice, slides and pictures are processed on this computer. Only the words of the citations go to PubMed, Crossref and arXiv;
--offline turns that off too."""
import argparse, glob, os, re, shutil, subprocess, sys, time
Q = os.path.dirname(os.path.abspath(__file__)); PY = sys.executable


def step(name, *a):
    t = time.time(); print(f"[{name}]", flush=True); r = subprocess.run([PY, os.path.join(Q, name + ".py"), *a])
    if r.returncode: sys.exit(f"Stopped at step \"{name}\": the message above says why. The steps already done are kept: run the same command again.")
    print(f"    {time.time() - t:.0f} s", flush=True)


def compose(L, U, title, network):
    step("tables", L); step("lecture", L, *(["--title", title] if title else [])); shutil.rmtree(L + "/images", ignore_errors=True); step("images", L)
    for f in glob.glob(L + "/*.pptx"): os.remove(f)
    step("presentation", L); step("articles", L, *([] if network else ["--offline"]))
    for d in ("images", "slide"): shutil.rmtree(f"{U}/{d}", ignore_errors=True)   # rebuilt from _work at every run
    for f in glob.glob(U + "/*.pptx"): os.remove(f)
    os.makedirs(U + "/slide"); [shutil.copy(f, U + "/slide") for f in glob.glob(L + "/slide_*.png")]
    shutil.copytree(L + "/images", U + "/images", ignore=shutil.ignore_patterns("*.json"))
    for f in glob.glob(L + "/*.pptx") + [L + "/cited_articles.xlsx"]: shutil.copy(f, U)
    open(U + "/lecture.md", "w").write(re.sub(r"\]\(slide_", "](slide/slide_", open(L + "/lecture.md").read()))
    print("Ready:", U)


def main():
    p = argparse.ArgumentParser(); p.add_argument("video", nargs="?"); p.add_argument("--out"); p.add_argument("--language"); p.add_argument("--title"); p.add_argument("--offline", action="store_true"); p.add_argument("--refresh"); p.add_argument("--lang", choices=["it", "en"]); a = p.parse_args()
    if a.lang: os.environ["RS_LANG"] = a.lang   # the steps are started from here and take it
    if a.refresh: return compose(os.path.abspath(a.refresh) + "/_work", os.path.abspath(a.refresh), a.title, not a.offline)
    if not a.video: p.error("no video given")
    v = a.video
    if re.match(r"https?://", v):
        if a.offline: sys.exit("With --offline the video must be a file on this computer.")
        U = os.path.abspath(a.out or "video_downloaded"); os.makedirs(U + "/_work", exist_ok=True)
        if not glob.glob(U + "/_work/video.*"):
            r = subprocess.run([PY, "-m", "yt_dlp", "--no-playlist", "-f", "bv*[height<=1080]+ba/b", "--merge-output-format", "mp4", "--ffmpeg-location", __import__("imageio_ffmpeg").get_ffmpeg_exe(), "-o", U + "/_work/video.%(ext)s", v])
            if r.returncode: sys.exit("The video cannot be downloaded from this address.")
        v = glob.glob(U + "/_work/video.*")[0]
    else:
        v = os.path.abspath(v)
        if not os.path.isfile(v): sys.exit(f"File not found: {v}")
        U = os.path.abspath(a.out or os.path.splitext(v)[0] + " - materials")
    L = U + "/_work"; os.makedirs(L, exist_ok=True)
    if not os.path.exists(L + "/transcript.json"): step("transcribe", v, L, *(["--language", a.language] if a.language else []))
    if not os.path.exists(L + "/slides.json"): step("slides", v, L)
    compose(L, U, a.title, not a.offline)


if __name__ == "__main__": main()
