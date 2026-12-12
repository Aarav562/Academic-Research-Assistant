"""Text to speech with Edge-TTS, which sends the text to Microsoft's speech service."""
import asyncio
import re

import aiohttp
import edge_tts

from utils.config import DEFAULT_TTS_VOICE
from voice.errors import SpeechError


def clean_text_for_speech(text: str) -> str:
    """Strips markdown symbols, code blocks and citation markers, so that clean prose is read."""
    text = re.sub(r'```[\s\S]*?```', '', text)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    text = re.sub(r'\s*\[\d+(?:\s*,\s*\d+)*\](?!\()', '', text)
    text = re.sub(r'^\s*#+\s*', '', text, flags=re.MULTILINE)
    text = re.sub(r'[*_]{1,3}([^*_]+)[*_]{1,3}', r'\1', text)
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'\s*\n+\s*', ' ', text)
    return text.strip()


async def _speak(text: str, voice: str, attempts: int = 5) -> bytes:
    for attempt in range(1, attempts + 1):
        try:
            stream = edge_tts.Communicate(text, voice=voice, receive_timeout=30).stream()
            return b"".join([part["data"] async for part in stream if part["type"] == "audio"])
        except aiohttp.ClientConnectionError:  # some networks drop these connections now and then, right away
            if attempt == attempts:
                raise
            await asyncio.sleep(0.3 * attempt)


def synthesize_speech(text: str, voice: str = DEFAULT_TTS_VOICE) -> bytes:
    """The text read aloud, as MP3."""
    words = clean_text_for_speech(text)
    if not words:
        raise SpeechError("There is nothing to read aloud here.")
    try:
        return asyncio.run(_speak(words, voice))
    except Exception as e:
        print(f"Text to speech failed: {e}")
        raise SpeechError("Reading aloud isn't available right now.", retryable=True)
