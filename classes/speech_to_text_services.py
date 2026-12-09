"""Speech to text with Azure AI Speech: messages dictated in the web app, in Polish or English.

The web back end (POST /api/v1/speech/transcriptions) passes what the browser recorded to SpeechToTextService and
returns the text. The front end puts it into the message box, where the user can correct it before sending it, so
the text reaches the concierge (and the scope guard) like a typed message.

Why the REST API for short audio (checked 2026-12-09):
- Fast transcription would take the browser's WebM/Opus as it is, but it is offered neither in switzerlandnorth
  (the region of the Speech resource) nor on its free tier F0.
- The Speech SDK (azure-cognitiveservices-speech) is a native library; the back end's Docker image does not carry it.
So the input is WAV, PCM 16-bit, 16 kHz, mono (the browser converts the recording), at most 60 seconds, with one
language per request: there is no language detection, the caller names pl-PL or en-US. Only the final text comes
back, no partial results. The free tier serves one request at a time; a second one at the same moment gets
HTTP 429 (SpeechThrottledError).

Key and region: the Key Vault secrets SPEECH-KEY and SPEECH-REGION (resource_deployment.bicep). The resource keeps
local (key) authentication enabled.

classes/speech_services.py is the older wrapper of the native SDK for the Magentic chat; it is not used here.
"""

import io
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import requests

# Languages of the web app's UI (PL | EN). The REST API takes one of them per request.
SUPPORTED_LOCALES = ("pl-PL", "en-US")
# The format the REST API for short audio takes as WAV
SAMPLE_RATE_HZ = 16000
CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2
CONTENT_TYPE = f"audio/wav; codecs=audio/pcm; samplerate={SAMPLE_RATE_HZ}"
# Limit of the REST API for short audio
MAX_AUDIO_SECONDS = 60

KEY_SECRET = "SPEECH-KEY"
REGION_SECRET = "SPEECH-REGION"

# RecognitionStatus values that mean "nothing to transcribe" rather than a failure
_NO_SPEECH_STATUSES = {"NoMatch", "InitialSilenceTimeout", "BabbleTimeout"}


@dataclass(frozen=True)
class Transcription:
    text: str
    locale: str
    # Length of the audio that was sent, in seconds
    duration_seconds: float


class SpeechToTextError(Exception):
    """Base class of the errors of this module."""


class AudioFormatError(SpeechToTextError):
    """The audio is not a WAV file the service takes (16 kHz, mono, PCM 16-bit), is empty, or is too long."""

    def __init__(self, message: str, *, too_long: bool = False):
        super().__init__(message)
        self.too_long = too_long


class NoSpeechError(SpeechToTextError):
    """The service heard no speech it could transcribe (silence, noise, another language)."""


class SpeechThrottledError(SpeechToTextError):
    """HTTP 429: on the free tier another request is running, or the service is scaling up."""

    def __init__(self, retry_after_seconds: int):
        super().__init__(f"Speech service is busy; retry after {retry_after_seconds} s")
        self.retry_after_seconds = retry_after_seconds


class SpeechServiceError(SpeechToTextError):
    """The service could not be reached or answered with an error (wrong key, quota, outage)."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def inspect_wav(audio: bytes, max_seconds: float = MAX_AUDIO_SECONDS) -> float:
    """Check that `audio` is WAV in the format of the REST API and not longer than `max_seconds`.

    Returns the duration in seconds, computed from the samples actually present (not from the header alone).
    """
    if not audio:
        raise AudioFormatError("The recording is empty.")
    try:
        with wave.open(io.BytesIO(audio), "rb") as reader:
            channels, width, rate = reader.getnchannels(), reader.getsampwidth(), reader.getframerate()
            frames = len(reader.readframes(reader.getnframes())) // max(1, channels * width)
    except (wave.Error, EOFError) as error:
        raise AudioFormatError(f"Not a PCM WAV file: {error}") from error
    if (channels, width, rate) != (CHANNELS, SAMPLE_WIDTH_BYTES, SAMPLE_RATE_HZ):
        raise AudioFormatError(
            f"Expected {SAMPLE_RATE_HZ} Hz, mono, 16-bit PCM; got {rate} Hz, {channels} channel(s), {width * 8}-bit."
        )
    if frames == 0:
        raise AudioFormatError("The recording has no samples.")
    duration = frames / SAMPLE_RATE_HZ
    if duration > max_seconds:
        raise AudioFormatError(f"The recording is {duration:.1f} s long; at most {max_seconds} s.", too_long=True)
    return duration


class SpeechToTextService:
    """Transcribes one short recording per call. Blocking (requests); the web back end calls it in a thread."""

    def __init__(
        self,
        key: str,
        region: str,
        *,
        timeout_seconds: float = 30.0,
        max_audio_seconds: float = MAX_AUDIO_SECONDS,
        session: Any = None,
    ):
        if not key or not region:
            raise ValueError("Speech key and region are required")
        self._key = key
        self._url = f"https://{region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"
        self._timeout = timeout_seconds
        self._max_audio_seconds = min(max_audio_seconds, MAX_AUDIO_SECONDS)
        # A requests.Session in tests; the module itself otherwise (no session shared between worker threads)
        self._http = session or requests

    @classmethod
    def from_key_vault(cls, read_secret: Callable[[str], str], **kwargs: Any) -> "SpeechToTextService":
        """Create the service with the key and region from Key Vault (e.g. SecretManager.get_secret)."""
        return cls(read_secret(KEY_SECRET), read_secret(REGION_SECRET), **kwargs)

    def transcribe(self, audio: bytes, locale: str) -> Transcription:
        """The text spoken in `audio` (WAV, see inspect_wav) in the language `locale` (pl-PL or en-US)."""
        if locale not in SUPPORTED_LOCALES:
            raise ValueError(f"Unsupported locale {locale!r}; use one of {', '.join(SUPPORTED_LOCALES)}")
        duration = inspect_wav(audio, self._max_audio_seconds)

        try:
            response = self._http.post(
                self._url,
                # masked: offensive words come back as asterisks
                params={"language": locale, "format": "simple", "profanity": "masked"},
                headers={
                    "Ocp-Apim-Subscription-Key": self._key,
                    "Content-Type": CONTENT_TYPE,
                    "Accept": "application/json",
                },
                data=audio,
                timeout=self._timeout,
            )
        except requests.RequestException as error:
            raise SpeechServiceError(f"Speech service not reachable: {type(error).__name__}") from error

        if response.status_code == 429:
            raise SpeechThrottledError(_retry_after(response))
        if response.status_code != 200:
            raise SpeechServiceError(f"Speech service answered HTTP {response.status_code}", status_code=response.status_code)
        try:
            payload = response.json()
        except ValueError as error:
            raise SpeechServiceError("Speech service sent an answer that is not JSON") from error

        status = payload.get("RecognitionStatus")
        text = (payload.get("DisplayText") or "").strip()
        if status == "Success" and text:
            return Transcription(text=text, locale=locale, duration_seconds=round(duration, 2))
        if status == "Success" or status in _NO_SPEECH_STATUSES:
            raise NoSpeechError(f"No speech recognized ({status})")
        raise SpeechServiceError(f"Recognition failed ({status})")


def _retry_after(response: Any) -> int:
    try:
        return max(1, int(response.headers.get("Retry-After", "")))
    except ValueError:
        return 2
