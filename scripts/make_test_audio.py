"""Swedish test voice notes, made with a free text-to-speech engine.

Reads the Swedish twin (note_sv) of the 18 demo notes and writes one audio file
per note to data/test_audio/, plus manifest.json with the expected text. Then
scripts/run_test_audio.py sends them through the real Whisper and LLM path as
soon as an AI_API_KEY is set.

Synthetic speech is cleaner than a real engineer in a van, so treat the result
as a floor check ("does Swedish reach the draft at all?"), not as accuracy.
Record 15-20 real notes before the pilot.

Engines, the first one found is used:
  piper   pip install piper-tts, plus the voice sv_SE-nst-medium (.onnx and
          .onnx.json from huggingface.co/rhasspy/piper-voices) in data/test_audio/voice/
  say     macOS, voice "Alva" (Swedish), built in
  espeak-ng -v sv   (robotic, but works offline everywhere)

Run:  python -m scripts.make_test_audio
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from app.store import DEMO_NOTES, HOLDOUT, ROOT

OUT = ROOT / "data" / "test_audio"
VOICE = OUT / "voice" / "sv_SE-nst-medium.onnx"


def engine() -> str | None:
    if VOICE.exists():
        try:
            import piper  # noqa: F401
            return "piper"
        except ImportError:
            pass
    if shutil.which("say") and "Alva" in subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout:
        return "say"
    if shutil.which("espeak-ng"):
        return "espeak-ng"
    return None


def speak(text: str, path: Path, how: str) -> Path:
    if how == "piper":
        import wave
        from piper import PiperVoice
        voice = PiperVoice.load(str(VOICE))
        path = path.with_suffix(".wav")
        with wave.open(str(path), "wb") as w:
            voice.synthesize_wav(text, w)
    elif how == "say":
        path = path.with_suffix(".m4a")
        subprocess.run(["say", "-v", "Alva", "--file-format=m4af", "-o", str(path), text], check=True)
    else:
        path = path.with_suffix(".wav")
        subprocess.run(["espeak-ng", "-v", "sv", "-s", "150", "-w", str(path), text], check=True)
    return path


def main() -> None:
    how = engine()
    if not how:
        sys.exit("No text-to-speech engine found. See the docstring for piper, say or espeak-ng.")
    OUT.mkdir(parents=True, exist_ok=True)
    truth = {h.job_id: h for h in HOLDOUT}
    manifest = []
    for n in DEMO_NOTES:
        h = truth[n["job_id"]]
        f = speak(h.note_sv, OUT / n["job_id"], how)
        manifest.append({"file": f.name, "job_id": n["job_id"], "site_id": n["site_id"], "plant_id": n["plant_id"],
                         "technician_id": n["technician_id"], "text_sv": h.note_sv, "engine": how})
        print(f.name)
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(manifest)} clips with {how} in {OUT}")


if __name__ == "__main__":
    main()
