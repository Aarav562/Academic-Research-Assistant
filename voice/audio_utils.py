import os
import time
import glob
from pathlib import Path
from utils.config import AUDIO_DIR

def get_temp_audio_path(prefix: str = "aura", extension: str = "mp3") -> Path:
    """Generate a unique timestamped file path in the audio directory."""
    timestamp = int(time.time() * 1000)
    return AUDIO_DIR / f"{prefix}_{timestamp}.{extension}"

def cleanup_old_audio_files(max_age_seconds: int = 300) -> None:
    """Remove audio files older than max_age_seconds to prevent disk clutter."""
    try:
        now = time.time()
        for filepath in glob.glob(str(AUDIO_DIR / "*.*")):
            if os.path.isfile(filepath):
                if now - os.path.getmtime(filepath) > max_age_seconds:
                    try:
                        os.remove(filepath)
                    except OSError:
                        pass
    except Exception as e:
        print(f"Audio cleanup error: {e}")