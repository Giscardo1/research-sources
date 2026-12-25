"""Local transcription with word times. Usage: transcribe.py VIDEO OUTDIR [--language it]   -> OUTDIR/transcript.json"""
import json, os, subprocess, sys, time
import imageio_ffmpeg
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(v, out, language=None):
    b = os.path.join(R, ".bin"); os.makedirs(b, exist_ok=True); os.makedirs(out, exist_ok=True)   # mlx_whisper calls "ffmpeg" by name
    if os.path.realpath(b + "/ffmpeg") != os.path.realpath(imageio_ffmpeg.get_ffmpeg_exe()):   # also when the skill was moved and the link is broken
        if os.path.lexists(b + "/ffmpeg"): os.remove(b + "/ffmpeg")
        os.symlink(imageio_ffmpeg.get_ffmpeg_exe(), b + "/ffmpeg")
    os.environ["PATH"] = b + ":" + os.environ["PATH"]; wav = out + "/_audio.wav"
    r = subprocess.run([b + "/ffmpeg", "-y", "-loglevel", "error", "-i", v, "-vn", "-ac", "1", "-ar", "16000", wav], capture_output=True, text=True)
    if r.returncode: json.dump(dict(language=None, segments=[], note="no audio"), open(out + "/transcript.json", "w")); print("no readable audio"); return
    import mlx_whisper
    t = time.time()
    r = mlx_whisper.transcribe(wav, path_or_hf_repo="mlx-community/whisper-large-v3-turbo", language=language, word_timestamps=True, condition_on_previous_text=False)
    seg = [dict(t0=round(s["start"], 2), t1=round(s["end"], 2), text=s["text"].strip(), no_speech=round(s.get("no_speech_prob", 0), 2), words=[[round(w["start"], 2), round(w["end"], 2), w["word"], round(float(w["probability"]), 2)] for w in s.get("words", [])]) for s in r["segments"] if s["text"].strip()]
    # the engine can repeat itself on silence or applause: drop a sentence identical to the two before it
    seg = [s for i, s in enumerate(seg) if not (i > 1 and s["text"] == seg[i - 1]["text"] == seg[i - 2]["text"])]
    json.dump(dict(language=r["language"], segments=seg, seconds=round(time.time() - t, 1)), open(out + "/transcript.json", "w"), ensure_ascii=False, indent=1); os.remove(wav)
    print("language", r["language"], "|", len(seg), "sentences |", round(time.time() - t, 1), "s")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[sys.argv.index("--language") + 1] if "--language" in sys.argv else None)
