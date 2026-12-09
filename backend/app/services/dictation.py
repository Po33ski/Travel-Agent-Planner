"""Dictation: sends a recording to Azure AI Speech (classes/speech_to_text_services.py) and maps its errors to API
errors.

One instance per app. It limits the recordings per user (each one uses audio minutes) and the recordings sent to
Speech at the same time: the free tier (F0) of the Speech resource serves one request at a time and answers a
second one with HTTP 429, so a recording waits up to SPEECH_QUEUE_SECONDS for its turn instead of failing at once.

The audio is held in memory for the one request only; neither the audio nor the text is stored or logged.
"""

import asyncio
import logging
import time
from typing import Any

from app.core.errors import AppError, ErrorCode
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.settings import Settings

logger = logging.getLogger(__name__)


class DictationService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._rate_limiter = SlidingWindowRateLimiter(settings.transcriptions_per_minute)
        self._slots = asyncio.Semaphore(settings.speech_max_concurrent)

    def check_rate_limit(self, user_id: str) -> None:
        """Count one recording of the user, or raise RateLimitError (429 RATE_LIMITED)."""
        # Few users: dropping the idle ones on every call is cheap and keeps the limiter small
        self._rate_limiter.forget_idle()
        self._rate_limiter.check(user_id)

    async def transcribe(self, transcriber: Any, audio: bytes, locale: str) -> Any:
        """The Transcription of `audio`. `transcriber` is AzureServices.speech_to_text (None: not configured)."""
        from classes.speech_to_text_services import (
            AudioFormatError,
            NoSpeechError,
            SpeechServiceError,
            SpeechThrottledError,
        )

        if transcriber is None:
            raise speech_not_configured()

        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=self.settings.speech_queue_seconds)
        except TimeoutError:
            raise AppError(
                "Dictation is busy. Please try again in a moment.",
                code=ErrorCode.SPEECH_BUSY,
                status_code=429,
                headers={"Retry-After": "5"},
            )

        started = time.monotonic()
        try:
            result = await asyncio.to_thread(transcriber.transcribe, audio, locale)
        except AudioFormatError as error:
            if error.too_long:
                raise AppError(
                    f"The recording is too long (at most {self.settings.max_audio_seconds} seconds).",
                    code=ErrorCode.SPEECH_AUDIO_TOO_LONG,
                    status_code=413,
                )
            raise AppError(
                "The recording cannot be read. Expected WAV, 16 kHz, mono, PCM 16-bit.",
                code=ErrorCode.SPEECH_AUDIO_INVALID,
                status_code=422,
            )
        except NoSpeechError as error:
            logger.info("Dictation (%s): no speech recognized: %s", locale, error)
            raise AppError(
                "No speech was recognized. Please speak clearly and try again.",
                code=ErrorCode.SPEECH_NO_MATCH,
                status_code=422,
            )
        except SpeechThrottledError as error:
            logger.warning("Dictation (%s): Speech answered 429", locale)
            raise AppError(
                "Dictation is busy. Please try again in a moment.",
                code=ErrorCode.SPEECH_BUSY,
                status_code=429,
                headers={"Retry-After": str(error.retry_after_seconds)},
            )
        except SpeechServiceError as error:
            # 401/403: wrong key, or the free tier's monthly hours are used up
            logger.error("Dictation (%s) failed: %s", locale, error)
            raise AppError(
                "Dictation is temporarily unavailable. Please type your message.",
                code=ErrorCode.SPEECH_UNAVAILABLE,
                status_code=503,
            )
        finally:
            self._slots.release()

        logger.info(
            "Dictation (%s): %.1f s of audio transcribed in %.1f s",
            locale,
            result.duration_seconds,
            time.monotonic() - started,
        )
        return result


def speech_not_configured() -> AppError:
    return AppError(
        "Dictation is not configured on the server.",
        code=ErrorCode.SPEECH_NOT_CONFIGURED,
        status_code=503,
    )
