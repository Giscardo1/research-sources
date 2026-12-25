#!/usr/bin/env python3
"""Who speaks when in a recording, on this computer.   voices.py AUDIO OUT.json [N]

OUT.json: [[start, end, voice], ...] with voices 0, 1, 2...; [] when the voice models are not installed, when there is no
speech, or when one voice only is found. N: how many people speak, when it is known: the answer is surer.

Two passes. A model cuts the speech where the voice changes and groups the stretches, but too finely: one person often
comes out as two or three voices. So the voices whose mean voice-print is alike are joined again, and a scrap of a few
seconds goes to the voice it resembles most. Nothing leaves the computer."""
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(os.path.dirname(HERE), "video", "models", "voices")
SR = 16000
LIKE = .5          # likeness (cosine of the mean voice-prints) from which two voices are one person: chosen on test conversations in Italian
TINY = (4, .02)    # a voice with less than 4 seconds, or less than 2% of the speech, is a scrap


def group(P, like=LIKE, n=None, tiny=None):
    """{fine voice: person} from P = {fine voice: (seconds, mean voice-print of length one)}.
    The two most alike voices become one while their likeness is at least `like`; then the scraps (tiny) and, when the
    number of people is told (n), the smallest voices are given to the voice each resembles most."""
    G = {k: [d, c, [k]] for k, (d, c) in P.items()}

    def join(i, j):
        c = G[i][0] * G[i][1] + G[j][0] * G[j][1]
        G[i] = [G[i][0] + G[j][0], c / (np.linalg.norm(c) + 1e-9), G[i][2] + G[j][2]]
        del G[j]

    def give_smallest():
        k = min(G, key=lambda x: G[x][0])
        join(max((x for x in G if x != k), key=lambda x: float(G[x][1] @ G[k][1])), k)
    while len(G) > 1:
        ks = list(G)
        s, i, j = max((float(G[a][1] @ G[b][1]), x, y) for x, a in enumerate(ks) for y, b in enumerate(ks) if x < y)
        if s < like:
            break
        join(ks[i], ks[j])
    total = sum(g[0] for g in G.values())
    while tiny and len(G) > 1 and min(g[0] for g in G.values()) < max(tiny[0], tiny[1] * total):
        give_smallest()
    while n and len(G) > n:
        give_smallest()
    return {k: p for p, g in enumerate(G.values()) for k in g[2]}


def relabel(pred, person):
    """[(start, end, person)]: a stretch whose fine voice has no print (too short) takes the person of the stretch nearest in time."""
    known = [(s, e, person[k]) for s, e, k in pred if k in person]
    near = lambda s, e: min(known, key=lambda x: max(0, x[0] - e, s - x[1]))[2]
    return [(s, e, person[k] if k in person else near(s, e)) for s, e, k in pred] if known else []


def first_pass(a, seg, emb, n=-1, threads=4):
    import sherpa_onnx
    cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg), num_threads=threads),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=threads),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=n, threshold=.5), min_duration_on=.3, min_duration_off=.5)
    return [(x.start, x.end, x.speaker) for x in sherpa_onnx.OfflineSpeakerDiarization(cfg).process(a).sort_by_start_time()]


def prints(a, pred, emb, threads=4):
    """{fine voice: (seconds, mean voice-print)} from its stretches of at least one second."""
    import sherpa_onnx
    ex, P = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=threads)), {}
    for s, e, k in pred:
        if e - s >= 1.0:
            st = ex.create_stream()
            st.accept_waveform(SR, a[int(s * SR):int(e * SR)])
            st.input_finished()
            x = np.array(ex.compute(st), dtype=np.float64)
            d, c = P.get(k, (0.0, 0.0))
            P[k] = (d + (e - s), c + (e - s) * x / (np.linalg.norm(x) + 1e-9))
    return {k: (d, c / (np.linalg.norm(c) + 1e-9)) for k, (d, c) in P.items()}


def tell(audio, n=None, models=MODELS):
    """[(start, end, person)], or None when the models are not there."""
    seg, emb = models + "/segmentation.onnx", models + "/embedding.onnx"
    if not (os.path.exists(seg) and os.path.exists(emb)):
        return None
    import imageio_ffmpeg
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", audio, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.float32)
    if len(a) < SR:
        return []
    pred = first_pass(a, seg, emb)
    return relabel(pred, group(prints(a, pred, emb), n=n, tiny=TINY))


def main():
    audio, out, n = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else None
    t, who = time.time(), tell(audio, n or None)
    with open(out, "w", encoding="utf-8") as f:
        json.dump([[round(s, 2), round(e, 2), int(v)] for s, e, v in who or []], f)
    print("voice models not installed: voices not told apart" if who is None else f"voices: {len({v for _, _, v in who})} | {round(time.time() - t, 1)} s", flush=True)


if __name__ == "__main__":
    main()
