import os
import tempfile
from typing import Optional

def transcribe_audio(audio_bytes: bytes) -> Optional[str]:
    """
    Transcribes raw audio bytes to text.
    Prioritizes SpeechRecognition to avoid Hugging Face download freezes.
    """
    if not audio_bytes:
        return None

    # Save audio bytes to a temporary WAV file
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as temp_audio:
        temp_audio.write(audio_bytes)
        temp_path = temp_audio.name

    transcript = None

    # Strategy 1: Instant online recognition via SpeechRecognition (Fast & no HF model download required)
    try:
        import speech_recognition as sr
        recognizer = sr.Recognizer()
        with sr.AudioFile(temp_path) as source:
            audio_data = recognizer.record(source)
            transcript = recognizer.recognize_google(audio_data)
            if transcript:
                print(f"[STT] Transcribed via SpeechRecognition: {transcript}")
    except Exception as e:
        print(f"[STT] SpeechRecognition pass skipped or failed: {e}")

    # Strategy 2: Fallback to local Faster-Whisper
    if not transcript:
        try:
            from faster_whisper import WhisperModel
            model = WhisperModel("tiny", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(temp_path, beam_size=5)
            text_segments = [segment.text for segment in segments]
            transcript = " ".join(text_segments).strip()
            if transcript:
                print(f"[STT] Transcribed via Faster-Whisper: {transcript}")
        except Exception as e:
            print(f"[STT] Faster-Whisper unavailable: {e}")

    # Clean up temporary WAV file
    if os.path.exists(temp_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass

    return transcript if transcript and transcript.strip() else None