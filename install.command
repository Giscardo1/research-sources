#!/bin/bash
# Installs the research-sources skill for Claude Code in ~/.claude/skills, with its Python environments and its models,
# downloaded once; after that documents, images and recordings are read offline.
# Needs a Mac with Apple silicon, macOS 14+, about 18 GB free, network. Double-click it (first time: right-click > Open).
# An earlier copy is moved to ~/.claude/skills-old with the date.
set -u
HERE="$(cd "$(dirname "$0")" && pwd -P)"; DEST="$HOME/.claude/skills/research-sources"
[ -x /opt/homebrew/bin/brew ] && eval "$(/opt/homebrew/bin/brew shellenv)"
export PATH="$PATH:$HOME/.local/bin"
command -v uv >/dev/null || { command -v brew >/dev/null && brew install uv; }
command -v uv >/dev/null || { echo "uv is missing: https://docs.astral.sh/uv/"; exit 1; }

if [ "$HERE" != "$(cd "$DEST" 2>/dev/null && pwd -P)" ]; then
  if [ -e "$DEST" ]; then mkdir -p "$HOME/.claude/skills-old"; mv "$DEST" "$HOME/.claude/skills-old/research-sources-$(date +%Y%m%d-%H%M%S)"; fi
  mkdir -p "$DEST" && rsync -a --exclude ".venv*" --exclude ".bin" --exclude "__pycache__" --exclude ".git" --exclude "models" "$HERE/" "$DEST/"
fi

echo "== Documents and OCR"
RS_DEST="$DEST/documents" NO_PAUSE=1 bash "$DEST/documents/install.command"

echo "== Video, speech and checks"
cd "$DEST/video" || exit 1
[ -x .venv/bin/python ] || uv venv -q --python 3.12 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt || exit 1
HF_HUB_DISABLE_TELEMETRY=1 .venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('mlx-community/whisper-large-v3-turbo')" >/dev/null || echo "  speech model not downloaded: it will be at the first use"
# the two models that tell the voices of a recording apart (33 MB), from the releases of sherpa-onnx
B=https://github.com/k2-fsa/sherpa-onnx/releases/download; V="$DEST/video/models/voices"; mkdir -p "$V"
if [ ! -s "$V/segmentation.onnx" ]; then
  curl -fsL -m 300 -o "$V/seg.tar.bz2" "$B/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2" && tar xjf "$V/seg.tar.bz2" -C "$V" \
    && mv "$V/sherpa-onnx-pyannote-segmentation-3-0/model.onnx" "$V/segmentation.onnx" && mv "$V/sherpa-onnx-pyannote-segmentation-3-0/LICENSE" "$V/LICENSE-segmentation"
  rm -rf "$V/seg.tar.bz2" "$V/sherpa-onnx-pyannote-segmentation-3-0"
fi
[ -s "$V/embedding.onnx" ] || curl -fsL -m 300 -o "$V/embedding.onnx" "$B/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx" || rm -f "$V/embedding.onnx"
[ -s "$V/segmentation.onnx" ] && [ -s "$V/embedding.onnx" ] || echo "  voice models not downloaded: recordings are read all the same, without telling who speaks"
cd "$DEST" && video/.venv/bin/python -m unittest discover -s tests 2>&1 | tail -3
echo "Installed in $DEST. In Claude Code ask, for example: \"read these papers and this lecture into a research folder\"."
[ -t 0 ] && [ -z "${NO_PAUSE:-}" ] && read -r -p "Press Enter to close "
exit 0
