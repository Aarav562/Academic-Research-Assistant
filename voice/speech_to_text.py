"""Speech to text with Whisper on this server's CPU. Recordings are neither stored nor sent anywhere."""
import io
import threading
import time
from functools import lru_cache
from typing import Sequence

import av
import numpy as np

from utils import config
from voice.errors import SpeechError

SAMPLE_RATE = 16_000  # what Whisper expects
MAX_SECONDS = 125  # the browser stops recording after 120

_LOCK = threading.Lock()  # one at a time: they compete for the same CPU cores


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel
    from faster_whisper.utils import download_model

    try:  # the local copy if there is one, without asking the Hub about it on every start
        path = download_model(config.WHISPER_MODEL, local_files_only=True)
    except Exception:
        for attempt in range(5):
            try:
                path = download_model(config.WHISPER_MODEL)
                break
            except Exception as e:  # finished files are kept, so another attempt continues from there
                print(f"Downloading the speech model failed (attempt {attempt + 1} of 5): {e}")
                if attempt == 4:
                    raise
                time.sleep(attempt + 1)
    return WhisperModel(path, device="cpu", compute_type="int8")


def warm_up() -> None:
    """Load the model, and download it on the first start."""
    try:
        with _LOCK:
            _model()
    except Exception as e:
        print(f"The speech model could not be loaded and will be tried again on the next recording: {e}")


def _decode(audio: bytes) -> np.ndarray:
    """Any format a browser records (WebM, MP4, WAV, ...) as mono 16 kHz samples.

    faster-whisper can do this too, but its call doesn't fit current versions of PyAV.
    """
    samples, total = [], 0
    try:
        with av.open(io.BytesIO(audio)) as container:
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                for part in resampler.resample(frame):
                    samples.append(part.to_ndarray().ravel())
                    total += len(samples[-1])
                if total > MAX_SECONDS * SAMPLE_RATE:
                    raise SpeechError("Recordings can be up to two minutes long.")
            samples += [part.to_ndarray().ravel() for part in resampler.resample(None)]
    except (av.FFmpegError, IndexError, ValueError) as e:
        print(f"Unreadable recording: {e}")
        raise SpeechError("This recording can't be read. Record your question again.")
    return np.concatenate(samples).astype(np.float32) / 32768 if samples else np.zeros(0, np.float32)


def transcribe_audio(audio: bytes, hints: Sequence[str] = ()) -> str:
    """The words in a recording. ``hints`` are names that may come up, such as the titles of papers.

    Without them Whisper writes "coal bear" for ColBERT.
    """
    samples = _decode(audio)
    text = ""
    if len(samples):
        try:
            with _LOCK:
                segments, _ = _model().transcribe(samples, beam_size=5, vad_filter=True,
                                                  hotwords=", ".join(hints) or None)
                text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as e:
            print(f"Speech to text failed: {e}")
            raise SpeechError("Speech recognition isn't ready. Try again in a minute, or type your question.",
                              retryable=True)
    if not text:
        raise SpeechError("No words recognised. Check your microphone and record your question again.")
    return text
