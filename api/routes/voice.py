import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

import voice as speech
from api.auth import current_user
from api.db import get_db
from api.models import Message, Paper, User
from api.routes.common import owned
from utils import config

MAX_RECORDING_BYTES = 5 * 1024 * 1024  # two minutes in any format a browser records


def _enabled():
    if not config.VOICE_ENABLED:
        raise HTTPException(404, "Voice is turned off on this server.")


router = APIRouter(prefix="/api/voice", tags=["voice"], dependencies=[Depends(_enabled)])


class Transcript(BaseModel):
    text: str


def _http_error(e: speech.SpeechError) -> HTTPException:
    return HTTPException(503 if e.retryable else 422, str(e))


@router.post("/transcriptions", response_model=Transcript)
def transcribe(file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn a recorded question into text. The recording is not kept."""
    audio = file.file.read(MAX_RECORDING_BYTES + 1)
    if len(audio) > MAX_RECORDING_BYTES:
        raise HTTPException(422, "Recordings can be up to two minutes long.")
    papers = db.scalars(select(Paper).where(Paper.owner_id == user.id).order_by(Paper.created_at.desc()).limit(20))
    hints = [p.title or p.filename for p in papers]
    db.close()  # this can take a while, so don't hold on to a connection
    try:
        return Transcript(text=speech.transcribe_audio(audio, hints))
    except speech.SpeechError as e:
        raise _http_error(e)


@router.get("/messages/{message_id}", response_class=Response)
def read_aloud(message_id: uuid.UUID, voice: str = Query(config.DEFAULT_TTS_VOICE),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    """An answer as MP3."""
    if voice not in config.AVAILABLE_VOICES:
        raise HTTPException(422, "Unknown voice.")
    message = owned(db, Message, message_id, user, "Message")
    if message.role != "assistant" or message.status != "complete":
        raise HTTPException(409, "Only finished answers can be read aloud.")
    text = message.content
    db.close()
    try:
        return Response(speech.synthesize_speech(text, voice), media_type="audio/mpeg",
                        headers={"Cache-Control": "private, max-age=3600"})
    except speech.SpeechError as e:
        raise _http_error(e)
