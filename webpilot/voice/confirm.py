"""Says a goal back to the user, who then has to say "Ja"."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from webpilot.voice.asr import MODELS, VoiceError
from webpilot.voice.spoken import for_speech

VOICE = "de_DE-thorsten-medium"


def can_speak(folder: Path = MODELS) -> bool:
    return find_spec("piper_tts") is not None and (folder / f"{VOICE}.onnx").is_file()


def question(goal: str) -> str:
    return f"Ich habe verstanden: {goal.strip().rstrip('.')}. Soll ich das machen? Sagen Sie Ja."


def speak(text: str, folder: Path = MODELS) -> bytes:
    """A WAV file. Piper runs as a program of its own, because its licence (GPL) is not ours."""
    if not can_speak(folder):
        raise VoiceError("the German voice is missing: webpilot voice setup")
    with tempfile.TemporaryDirectory() as temporary:
        said, sound = Path(temporary) / "text.txt", Path(temporary) / "speech.wav"
        said.write_text(" ".join(for_speech(text).split()), encoding="utf-8")
        model = str(folder / f"{VOICE}.onnx")
        command = [sys.executable, "-X", "utf8", "-m", "piper_tts", "-m", model,
                   "-i", str(said), "-f", str(sound)]  # fmt: skip
        try:
            done = subprocess.run(command, capture_output=True, timeout=60, check=False)  # noqa: S603
        except subprocess.TimeoutExpired as error:
            raise VoiceError("the German voice took too long") from error
        if done.returncode or not sound.is_file():
            raise VoiceError("the German voice did not work")
        return sound.read_bytes()


def setup() -> None:
    """Downloads both models, about 530 MB."""
    from webpilot.voice.asr import Listener

    Listener().load(download=True)
    if not can_speak():
        if find_spec("piper") is None:
            raise VoiceError("speech is not installed: uv sync --group voice")
        subprocess.run(  # noqa: S603
            [sys.executable, "-m", "piper.download_voices", "--download-dir", str(MODELS), VOICE],
            check=True,
        )
