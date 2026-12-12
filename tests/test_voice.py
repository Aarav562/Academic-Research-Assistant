"""The speech model and Microsoft's service are stand-ins; decoding recordings is real."""
import io
import types
import unittest
from unittest.mock import AsyncMock, patch

import aiohttp
import av
import numpy as np

from voice import SpeechError, speech_to_text, synthesize_speech, transcribe_audio
from voice.text_to_speech import clean_text_for_speech


def recording(seconds: float, container: str = "webm", codec: str = "libopus") -> bytes:
    """A tone, in the format Chrome and Firefox (webm) or Safari (mp4) record."""
    out, rate = io.BytesIO(), 48_000
    with av.open(out, "w", format=container) as file:
        stream = file.add_stream(codec, rate=rate)
        tone = (np.sin(np.arange(int(seconds * rate)) / 20) * 8000).astype(np.int16)[None, :]
        frame = av.AudioFrame.from_ndarray(tone, format="s16", layout="mono")
        frame.sample_rate = rate
        resampler = av.AudioResampler(stream.codec_context.format, "mono", rate,
                                      frame_size=stream.codec_context.frame_size or 960)
        for part in resampler.resample(frame) + resampler.resample(None):
            file.mux(stream.encode(part))
        file.mux(stream.encode(None))
    return out.getvalue()


class FakeWhisper:
    words = ["How does ColBERT", "work?"]

    def transcribe(self, samples, **options):
        self.samples, self.options = samples, options
        return (types.SimpleNamespace(text=f" {w}") for w in self.words), None


class TranscribeTest(unittest.TestCase):
    def setUp(self):
        self.model = FakeWhisper()
        patcher = patch.object(speech_to_text, "_model", lambda: self.model)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_formats_browsers_record(self):
        for container, codec in (("webm", "libopus"), ("mp4", "aac"), ("wav", "pcm_s16le")):
            with self.subTest(container):
                self.assertEqual(transcribe_audio(recording(2, container, codec), ["ColBERT", "LoRA"]), "How does ColBERT work?")
                self.assertAlmostEqual(len(self.model.samples) / speech_to_text.SAMPLE_RATE, 2, delta=0.1)
                self.assertGreater(np.abs(self.model.samples).max(), 0.1)
                self.assertEqual(self.model.options["hotwords"], "ColBERT, LoRA")

    def test_bad_recordings_are_explained(self):
        for audio, message in ((b"not audio", "can't be read"), (b"", "can't be read"),
                               (recording(speech_to_text.MAX_SECONDS + 5), "two minutes")):
            with self.subTest(message), self.assertRaisesRegex(SpeechError, message) as caught:
                transcribe_audio(audio)
            self.assertFalse(caught.exception.retryable)

    def test_silence_and_a_missing_model_are_different(self):
        self.model.words = []
        with self.assertRaisesRegex(SpeechError, "No words") as caught:
            transcribe_audio(recording(1))
        self.assertFalse(caught.exception.retryable)
        with patch.object(speech_to_text, "_model", side_effect=OSError("no network")), \
                self.assertRaisesRegex(SpeechError, "isn't ready") as caught:
            transcribe_audio(recording(1))
        self.assertTrue(caught.exception.retryable)


class SpeakTest(unittest.TestCase):
    def test_only_prose_is_read(self):
        self.assertEqual(
            clean_text_for_speech("## Result\n**LoRA** trains `A` and `B` [1], see [the paper](http://x) [2, 3].\n\n- Fast\n- Small [4]"),
            "Result LoRA trains A and B, see the paper. Fast Small")

    def test_failures(self):
        with self.assertRaises(SpeechError) as caught:
            synthesize_speech("[1]")
        self.assertFalse(caught.exception.retryable)
        with patch("voice.text_to_speech.edge_tts.Communicate", side_effect=OSError("offline")), \
                self.assertRaisesRegex(SpeechError, "available") as caught:
            synthesize_speech("Hello")
        self.assertTrue(caught.exception.retryable)

    def test_dropped_connections_are_tried_again(self):
        async def stream():
            yield {"type": "SentenceBoundary"}
            yield {"type": "audio", "data": b"mp3"}

        dropped = aiohttp.ClientConnectionError("reset")
        with patch("voice.text_to_speech.edge_tts.Communicate",
                   side_effect=[dropped, dropped, types.SimpleNamespace(stream=stream)]), \
                patch("voice.text_to_speech.asyncio.sleep", AsyncMock()):
            self.assertEqual(synthesize_speech("Hello"), b"mp3")


if __name__ == "__main__":
    unittest.main()
