"""Dictation: the user records a message in the browser, the back end turns it into text with Azure AI Speech.

GET  /speech/config          is dictation available, its languages and limits (the front end hides the microphone
                             when it is not)
POST /speech/transcriptions  body: the recording as audio/wav (16 kHz, mono, PCM 16-bit, at most 60 s);
                             ?language=pl-PL|en-US; answer: the text

The text goes back to the message box, not to the concierge: the user checks it and sends it as a typed message
(the scope guard and the limits of POST /conversations/{id}/messages apply to it then).
"""

from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.deps import DictationDep, ServicesDep, SettingsDep
from app.auth.dependencies import CurrentUser
from app.core.errors import AppError, ErrorCode
from app.schemas.errors import COMMON_ERROR_RESPONSES, ErrorResponse
from app.schemas.speech import SpeechConfigResponse, SpeechLocale, TranscriptionResponse

router = APIRouter(prefix="/speech", tags=["speech"], responses=COMMON_ERROR_RESPONSES)

WAV_CONTENT_TYPES = {"audio/wav", "audio/wave", "audio/x-wav", "audio/vnd.wave"}
# WAV header and possible extra chunks next to the samples
_WAV_OVERHEAD_BYTES = 4096


def max_audio_bytes(max_audio_seconds: int) -> int:
    from classes.speech_to_text_services import CHANNELS, SAMPLE_RATE_HZ, SAMPLE_WIDTH_BYTES

    return max_audio_seconds * SAMPLE_RATE_HZ * CHANNELS * SAMPLE_WIDTH_BYTES + _WAV_OVERHEAD_BYTES


@router.get("/config", response_model=SpeechConfigResponse, summary="Is dictation available, and its limits")
async def speech_config(user: CurrentUser, settings: SettingsDep, services: ServicesDep) -> SpeechConfigResponse:
    from classes.speech_to_text_services import SAMPLE_RATE_HZ, SUPPORTED_LOCALES

    return SpeechConfigResponse(
        enabled=services.speech_to_text is not None,
        languages=list(SUPPORTED_LOCALES),
        max_audio_seconds=settings.max_audio_seconds,
        sample_rate=SAMPLE_RATE_HZ,
    )


@router.post(
    "/transcriptions",
    response_model=TranscriptionResponse,
    summary="Turn a recording into text (for the message box)",
    responses={
        413: {"model": ErrorResponse, "description": "The recording is longer than the limit."},
        415: {"model": ErrorResponse, "description": "The body is not audio/wav."},
        429: {"model": ErrorResponse, "description": "Too many recordings, or Speech is busy (Retry-After)."},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"audio/wav": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def transcribe(
    request: Request,
    user: CurrentUser,
    settings: SettingsDep,
    services: ServicesDep,
    dictation: DictationDep,
    language: Annotated[SpeechLocale, Query(description="Language spoken in the recording.")],
) -> TranscriptionResponse:
    if services.speech_to_text is None:
        from app.services.dictation import speech_not_configured

        raise speech_not_configured()

    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in WAV_CONTENT_TYPES:
        raise AppError(
            "Send the recording as audio/wav.",
            code=ErrorCode.SPEECH_AUDIO_INVALID,
            status_code=415,
        )

    dictation.check_rate_limit(user.user_id)
    audio = await _read_body(request, max_audio_bytes(settings.max_audio_seconds), settings.max_audio_seconds)
    result = await dictation.transcribe(services.speech_to_text, audio, language)
    return TranscriptionResponse(text=result.text, language=result.locale, duration_seconds=result.duration_seconds)


async def _read_body(request: Request, limit: int, max_seconds: int) -> bytes:
    """The request body, read in chunks and refused as soon as it passes `limit` bytes."""
    too_long = AppError(
        f"The recording is too long (at most {max_seconds} seconds).",
        code=ErrorCode.SPEECH_AUDIO_TOO_LONG,
        status_code=413,
    )
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise too_long
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise too_long
    return bytes(body)
