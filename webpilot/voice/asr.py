"""German speech to text on this computer. The recording is not sent anywhere and not kept."""

from __future__ import annotations

import os
import threading
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from webpilot.voice.spoken import tidy

if TYPE_CHECKING:
    import numpy as np

MODELS = Path(os.environ.get("WEBPILOT_VOICE_MODELS", str(Path(".cache") / "voice")))
MOST_BYTES = 12_000_000
MOST_SECONDS = 90
_RATE = 16_000
_WORDS = (
    "M wie Martha, E wie Emil, O wie Otto, R wie Richard, H wie Heinrich, "
    "BAföG, Fachsemester, Steuer-ID, Vollkasko, Teilkasko, Haftpflicht"
)
"""Words that the forms ask for and that the model would otherwise write differently."""


class VoiceError(RuntimeError):
    pass


class Heard(BaseModel):
    text: str
    """With dates, numbers and spelled names as a form needs them."""
    raw: str
    """What the speech model wrote."""


class Listener:
    """Loads the model with the first recording and keeps it, because that takes a while."""

    def __init__(self, size: str = "", folder: Path = MODELS) -> None:
        self._size = size or os.environ.get("WEBPILOT_VOICE_SIZE", "small")
        self._folder = folder
        self._model: Any = None
        self._lock = threading.Lock()

    def installed(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False
        return any(self._folder.glob(f"models--*faster-whisper-{self._size}/snapshots/*/model.bin"))

    def load(self, *, download: bool = False) -> None:
        if self._model is None:
            try:
                from faster_whisper import WhisperModel
            except ImportError as error:
                raise VoiceError("speech is not installed: uv sync --group voice") from error
            if not download and not self.installed():
                raise VoiceError("the speech model is missing: webpilot voice setup")
            self._model = WhisperModel(
                self._size, device="cpu", compute_type="int8", download_root=str(self._folder),
                local_files_only=not download,
            )  # fmt: skip

    def hear(self, recording: bytes) -> Heard:
        """WAV, WebM, Ogg, M4A and MP3 all work."""
        if len(recording) > MOST_BYTES:
            raise VoiceError("the recording is too large")
        with self._lock:
            self.load()
            sound = _decode(recording)
            parts, _ = self._model.transcribe(
                sound, language="de", beam_size=5, vad_filter=True,
                condition_on_previous_text=False, hotwords=_WORDS,
            )  # fmt: skip
            raw = " ".join(part.text.strip() for part in parts)
        return Heard(text=tidy(raw), raw=raw)


def _decode(recording: bytes) -> np.ndarray[Any, Any]:
    """Stops at the time limit, so that a small file cannot unpack into hours of sound."""
    import av
    import numpy as np

    pieces: list[np.ndarray[Any, Any]] = []
    length = 0
    try:
        with av.open(BytesIO(recording), mode="r") as container:
            resampler = av.AudioResampler(format="s16", layout="mono", rate=_RATE)
            for frame in container.decode(audio=0):
                for piece in resampler.resample(frame):
                    pieces.append(piece.to_ndarray().reshape(-1))
                    length += pieces[-1].size
                if length > MOST_SECONDS * _RATE:
                    raise VoiceError(f"please say it in less than {MOST_SECONDS} seconds")
            pieces += [piece.to_ndarray().reshape(-1) for piece in resampler.resample(None)]
    except (av.FFmpegError, IndexError, ValueError) as error:
        raise VoiceError("this is not a recording that can be read") from error
    if not length:
        raise VoiceError("the recording is empty")
    return np.concatenate(pieces).astype(np.float32) / 32768
