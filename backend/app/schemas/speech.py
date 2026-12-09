"""Dictation: the recording of the browser turned into text by Azure AI Speech."""

from typing import Literal

from pydantic import BaseModel, Field

# SUPPORTED_LOCALES of classes/speech_to_text_services.py (a test checks that they match)
SpeechLocale = Literal["pl-PL", "en-US"]


class SpeechConfigResponse(BaseModel):
    """What the front end needs to show the microphone and record in the right format."""

    enabled: bool = Field(description="False when Speech is not configured or turned off: the microphone is hidden.")
    languages: list[SpeechLocale] = Field(description="Languages the recording can be in; one per recording.")
    max_audio_seconds: int = Field(description="Longest recording; the front end stops recording at this limit.")
    sample_rate: int = Field(description="Sample rate of the WAV to send (mono, PCM 16-bit).")


class TranscriptionResponse(BaseModel):
    text: str = Field(description="The recognized text, for the message box (it is not sent to the concierge).")
    language: SpeechLocale
    duration_seconds: float = Field(description="Length of the recording.")
