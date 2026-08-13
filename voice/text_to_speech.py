import re
import asyncio
import edge_tts
from voice.audio_utils import get_temp_audio_path, cleanup_old_audio_files
from utils.config import DEFAULT_TTS_VOICE

def clean_text_for_speech(text: str) -> str:
    """
    Strips markdown symbols, code blocks, and source citations 
    so the speech synthesizer reads clean prose.
    """
    # Remove code blocks
    text = re.sub(r'```[\s\S]*?```', '', text)
    # Remove inline code
    text = re.sub(r'`[^`]*`', '', text)
    # Remove headings (# Header)
    text = re.sub(r'#+\s*', '', text)
    # Remove bold/italic formatting
    text = re.sub(r'[*_]{1,3}([^*_]+)[*_]{1,3}', r'\1', text)
    # Remove markdown links
    text = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    # Remove bullet points symbols at start of line
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    # Remove duplicate newlines
    text = re.sub(r'\n+', ' ', text)
    return text.strip()

async def _generate_speech_async(text: str, voice: str, rate: str, output_path: str):
    """Internal async runner for Edge-TTS."""
    clean_prompt = clean_text_for_speech(text)
    if not clean_prompt:
        clean_prompt = "I have completed the task."
        
    communicate = edge_tts.Communicate(clean_prompt, voice=voice, rate=rate)
    await communicate.save(output_path)

def synthesize_speech(text: str, voice: str = DEFAULT_TTS_VOICE, rate: str = "+0%") -> str:
    """
    Synthesize text to audio using Edge-TTS.
    Returns the string path to the generated audio file.
    """
    cleanup_old_audio_files()
    output_path = str(get_temp_audio_path(prefix="aura_speech", extension="mp3"))
    
    try:
        # Run async function in standard event loop
        asyncio.run(_generate_speech_async(text, voice, rate, output_path))
        return output_path
    except Exception as e:
        print(f"[TTS] Error synthesizing speech: {e}")
        return ""