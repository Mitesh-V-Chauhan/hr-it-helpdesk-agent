"""Speech in and speech out, both running locally. Neither one makes any decisions."""

import io
import re
import wave
from pathlib import Path

import av
import httpx2
import numpy as np
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro

from .config import settings

VOICE_FILES = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MAX_SECONDS = 60
# Names the words Whisper would otherwise mishear.
VOCABULARY = "HR and IT helpdesk. Employee E102. Annual leave, casual leave, VPN, laptop, ticket."

_DIGITS = {
    "zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "to": "2", "too": "2",
    "three": "3", "four": "4", "for": "4", "five": "5", "six": "6", "seven": "7",
    "eight": "8", "nine": "9",
}  # fmt: skip
_SPOKEN_ID = re.compile(
    r"\bE[\s.,-]*((?:(?:\d|" + "|".join(_DIGITS) + r")(?:[\s.,-]+|(?=\d)|\b)){3})(?!\d)",
    re.IGNORECASE,
)


class BadAudio(ValueError):
    """The recording is empty, too long or not audio."""


def fix_spoken_ids(text: str) -> str:
    """Turn "E one oh two", "E 102" and "E-1-0-2" into "E102"."""

    def join(match: re.Match) -> str:
        parts = re.findall(r"\d|[a-z]+", match[1].lower())
        return "E" + "".join(_DIGITS.get(p, p) for p in parts) + " "

    return re.sub(r" +([?.!,'’]|$)", r"\1", _SPOKEN_ID.sub(join, text)).strip()


def for_speech(text: str) -> str:
    """Drop marks that make sense on screen but not aloud."""
    text = re.sub(r"\s*\[\d+\]", "", text)
    text = re.sub(r"\[(\w+) REDACTED\]", "a private detail", text)
    text = re.sub(r"\bINR\s?([\d,]+)", r"\1 rupees", text)
    # Read identifiers one character at a time.
    text = re.sub(r"\b(?:T-|E)\d+\b", lambda m: " ".join(m[0].replace("-", "")), text)
    return re.sub(r"[*_#`]", "", text)


def _decode(audio: bytes) -> np.ndarray:
    """Decode to the 16 kHz mono floats Whisper expects.

    faster-whisper has a helper for this, but it breaks with current PyAV releases.
    """
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(io.BytesIO(audio)) as container:
        frames = [f for frame in container.decode(audio=0) for f in resampler.resample(frame)]
    frames += resampler.resample(None)
    if not frames:
        return np.zeros(0, dtype=np.float32)
    joined = np.concatenate([f.to_ndarray().reshape(-1) for f in frames])
    return joined.astype(np.float32) / 32768


def _download(name: str) -> Path:
    path = settings.models_dir / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        with httpx2.stream("GET", VOICE_FILES + name, follow_redirects=True, timeout=30) as reply:
            reply.raise_for_status()
            with partial.open("wb") as out:
                for block in reply.iter_bytes():
                    out.write(block)
        partial.rename(path)
    return path


class Voice:
    def __init__(self) -> None:
        self._whisper = WhisperModel(
            settings.whisper_model,
            device="cpu",
            compute_type="int8",
            download_root=str(settings.models_dir),
        )
        self._kokoro = Kokoro(
            str(_download("kokoro-v1.0.int8.onnx")), str(_download("voices-v1.0.bin"))
        )

    def transcribe(self, audio: bytes) -> str:
        """Accepts whatever the browser records: WebM, Ogg, MP4 or WAV."""
        try:
            samples = _decode(audio)
        except (av.error.FFmpegError, IndexError) as error:
            raise BadAudio("I couldn't read that recording.") from error
        if len(samples) > MAX_SECONDS * 16000:
            raise BadAudio(f"Please keep recordings under {MAX_SECONDS} seconds.")
        segments, _ = self._whisper.transcribe(
            samples, language="en", initial_prompt=VOCABULARY, vad_filter=True
        )
        return fix_spoken_ids(" ".join(s.text.strip() for s in segments))

    def speak(self, text: str) -> bytes:
        """Return a WAV file."""
        samples, rate = self._kokoro.create(for_speech(text), voice=settings.tts_voice)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return buffer.getvalue()
