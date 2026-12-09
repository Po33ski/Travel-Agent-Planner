"""Dictation: the WAV check and the REST call of SpeechToTextService, the endpoints, their errors and limits.

Offline: the REST API of Azure AI Speech is replaced by a fake session, the service behind the endpoints by
FakeSpeechToText.
"""

import asyncio
from typing import get_args

import pytest
import requests
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.core.errors import AppError
from app.main import create_app
from app.schemas.speech import SpeechLocale
from app.services.azure_services import _create_speech_to_text
from app.services.dictation import DictationService
from app.services.registry import ServiceRegistry
from classes.speech_to_text_services import (
    SUPPORTED_LOCALES,
    AudioFormatError,
    NoSpeechError,
    SpeechServiceError,
    SpeechThrottledError,
    SpeechToTextService,
    Transcription,
    inspect_wav,
)
from tests.conftest import ALICE, make_settings
from tests.fakes import FakeSpeechToText, make_wav

URL = "/api/v1/speech/transcriptions"
WAV = {"Content-Type": "audio/wav"}


# ------------------------------------------------------------------ the WAV check


def test_wav_in_the_right_format_passes_and_gives_its_length():
    assert inspect_wav(make_wav(2.5)) == pytest.approx(2.5)


@pytest.mark.parametrize(
    "audio",
    [
        b"",
        b"not a wav file at all",
        make_wav(1, rate=44100),
        make_wav(1, channels=2),
        make_wav(1, width=1),
        make_wav(0),
    ],
    ids=["empty", "not-wav", "44.1kHz", "stereo", "8-bit", "no-samples"],
)
def test_wav_in_another_format_is_refused(audio):
    with pytest.raises(AudioFormatError) as raised:
        inspect_wav(audio)
    assert not raised.value.too_long


def test_wav_longer_than_the_limit_is_refused_as_too_long():
    with pytest.raises(AudioFormatError) as raised:
        inspect_wav(make_wav(61))
    assert raised.value.too_long
    assert inspect_wav(make_wav(60)) == pytest.approx(60)


def test_duration_comes_from_the_samples_not_from_the_header():
    # A cut-off upload: the header promises 10 s, only the first second arrived
    audio = make_wav(10)
    assert inspect_wav(audio[: 44 + 16000 * 2]) == pytest.approx(1.0)


# ------------------------------------------------------------------ the REST call


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self._text = text

    def json(self):
        if self._text is not None:
            raise ValueError("not JSON")
        return self._payload


class FakeSession:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


def service(session) -> SpeechToTextService:
    return SpeechToTextService("secret-key", "switzerlandnorth", session=session)


@pytest.mark.parametrize("locale", SUPPORTED_LOCALES)
def test_transcribe_sends_the_wav_with_key_and_language(locale):
    session = FakeSession(FakeResponse(payload={"RecognitionStatus": "Success", "DisplayText": " Hello there. "}))
    audio = make_wav(1.5)

    result = service(session).transcribe(audio, locale)

    assert result == Transcription(text="Hello there.", locale=locale, duration_seconds=1.5)
    url, kwargs = session.calls[0]
    assert url == "https://switzerlandnorth.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1"
    assert kwargs["params"]["language"] == locale
    assert kwargs["headers"]["Ocp-Apim-Subscription-Key"] == "secret-key"
    assert kwargs["headers"]["Content-Type"] == "audio/wav; codecs=audio/pcm; samplerate=16000"
    assert kwargs["data"] == audio


def test_transcribe_refuses_another_language_and_a_bad_wav_before_calling_azure():
    session = FakeSession(FakeResponse(payload={}))
    with pytest.raises(ValueError):
        service(session).transcribe(make_wav(1), "de-DE")
    with pytest.raises(AudioFormatError):
        service(session).transcribe(make_wav(1, channels=2), "pl-PL")
    assert session.calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {"RecognitionStatus": "NoMatch"},
        {"RecognitionStatus": "InitialSilenceTimeout"},
        {"RecognitionStatus": "BabbleTimeout"},
        {"RecognitionStatus": "Success", "DisplayText": "   "},
    ],
)
def test_no_speech_is_its_own_error(payload):
    with pytest.raises(NoSpeechError):
        service(FakeSession(FakeResponse(payload=payload))).transcribe(make_wav(1), "en-US")


def test_http_429_is_throttling_with_retry_after():
    session = FakeSession(FakeResponse(status_code=429, headers={"Retry-After": "7"}))
    with pytest.raises(SpeechThrottledError) as raised:
        service(session).transcribe(make_wav(1), "pl-PL")
    assert raised.value.retry_after_seconds == 7


@pytest.mark.parametrize(
    "session",
    [
        FakeSession(FakeResponse(status_code=401)),
        FakeSession(FakeResponse(status_code=500)),
        FakeSession(FakeResponse(text="<html>")),
        FakeSession(FakeResponse(payload={"RecognitionStatus": "Error"})),
        FakeSession(error=requests.ConnectionError("down")),
    ],
    ids=["401", "500", "not-json", "status-error", "network"],
)
def test_service_failures_are_speech_service_errors(session):
    with pytest.raises(SpeechServiceError):
        service(session).transcribe(make_wav(1), "pl-PL")


def test_key_and_region_come_from_key_vault():
    secrets = {"SPEECH-KEY": "k", "SPEECH-REGION": "westeurope"}
    created = SpeechToTextService.from_key_vault(secrets.__getitem__)
    assert created._url.startswith("https://westeurope.stt.speech.microsoft.com/")


def test_locales_of_the_api_match_the_class():
    assert get_args(SpeechLocale) == SUPPORTED_LOCALES


# ------------------------------------------------------------------ start-up


def test_dictation_is_created_from_key_vault_and_is_optional():
    secrets = {"SPEECH-KEY": "k", "SPEECH-REGION": "switzerlandnorth"}
    assert isinstance(_create_speech_to_text(make_settings(), secrets.__getitem__), SpeechToTextService)

    def missing(name):
        raise KeyError(name)

    assert _create_speech_to_text(make_settings(), missing) is None
    assert _create_speech_to_text(make_settings(speech_to_text_enabled=False), secrets.__getitem__) is None


# ------------------------------------------------------------------ the endpoints


def make_client(services, **settings_overrides) -> TestClient:
    settings = make_settings(**settings_overrides)
    registry = ServiceRegistry(builder=None)
    registry.set_services(services)
    application = create_app(settings, registry=registry, config=services.config)
    application.dependency_overrides[get_current_user] = lambda: ALICE
    return TestClient(application)


@pytest.fixture
def speech():
    return FakeSpeechToText()


@pytest.fixture
def services(services, speech):
    services.speech_to_text = speech
    return services


def test_config_reports_languages_and_limits(client):
    response = client.get("/api/v1/speech/config")
    assert response.status_code == 200
    assert response.json() == {
        "enabled": True,
        "languages": ["pl-PL", "en-US"],
        "max_audio_seconds": 60,
        "sample_rate": 16000,
    }


@pytest.mark.parametrize("language", ["pl-PL", "en-US"])
def test_recording_comes_back_as_text(client, speech, language):
    audio = make_wav(3)
    response = client.post(URL, params={"language": language}, content=audio, headers=WAV)
    assert response.status_code == 200, response.text
    assert response.json() == {"text": speech.text, "language": language, "duration_seconds": 3.0}
    assert speech.calls == [(len(audio), language)]


def test_other_languages_are_a_validation_error(client, speech):
    for params in ({"language": "de-DE"}, {}):
        response = client.post(URL, params=params, content=make_wav(1), headers=WAV)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert speech.calls == []


def test_body_must_be_audio_wav(client, speech):
    response = client.post(URL, params={"language": "pl-PL"}, content=b"{}", headers={"Content-Type": "application/json"})
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "SPEECH_AUDIO_INVALID"
    assert speech.calls == []


def test_wav_in_another_format_is_refused(client):
    response = client.post(URL, params={"language": "pl-PL"}, content=make_wav(1, rate=48000), headers=WAV)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SPEECH_AUDIO_INVALID"


def test_too_long_recording_is_refused_before_azure(client, speech):
    response = client.post(URL, params={"language": "pl-PL"}, content=make_wav(61), headers=WAV)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "SPEECH_AUDIO_TOO_LONG"
    # Refused while reading the body, by its size
    assert speech.calls == []


def test_shorter_limit_from_settings(services):
    with make_client(services, max_audio_seconds=10) as client:
        assert client.get("/api/v1/speech/config").json()["max_audio_seconds"] == 10
        response = client.post(URL, params={"language": "en-US"}, content=make_wav(11), headers=WAV)
    assert response.status_code == 413


@pytest.mark.parametrize(
    "error, status, code",
    [
        (NoSpeechError("NoMatch"), 422, "SPEECH_NO_MATCH"),
        (SpeechThrottledError(4), 429, "SPEECH_BUSY"),
        (SpeechServiceError("HTTP 401", status_code=401), 503, "SPEECH_UNAVAILABLE"),
    ],
)
def test_speech_errors_become_api_errors(client, speech, error, status, code):
    speech.error = error
    response = client.post(URL, params={"language": "pl-PL"}, content=make_wav(1), headers=WAV)
    assert response.status_code == status
    body = response.json()["error"]
    assert body["code"] == code
    assert "401" not in body["message"]
    if code == "SPEECH_BUSY":
        assert response.headers["Retry-After"] == "4"


def test_not_configured_hides_the_microphone(services):
    services.speech_to_text = None
    with make_client(services) as client:
        assert client.get("/api/v1/speech/config").json()["enabled"] is False
        response = client.post(URL, params={"language": "pl-PL"}, content=make_wav(1), headers=WAV)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SPEECH_NOT_CONFIGURED"


def test_recordings_per_user_are_limited(services):
    with make_client(services, transcriptions_per_minute=2) as client:
        statuses = [
            client.post(URL, params={"language": "pl-PL"}, content=make_wav(1), headers=WAV).status_code
            for _ in range(3)
        ]
        last = client.post(URL, params={"language": "pl-PL"}, content=make_wav(1), headers=WAV)
    assert statuses == [200, 200, 429]
    assert last.json()["error"]["code"] == "RATE_LIMITED"
    assert "Retry-After" in last.headers


# ------------------------------------------------------------------ one recording at a time (free tier)


def run_two_at_once(settings_overrides, delay_seconds):
    dictation = DictationService(make_settings(**settings_overrides))
    speech = FakeSpeechToText(delay_seconds=delay_seconds)
    audio = make_wav(1)

    async def both():
        return await asyncio.gather(
            dictation.transcribe(speech, audio, "pl-PL"),
            dictation.transcribe(speech, audio, "en-US"),
            return_exceptions=True,
        )

    return asyncio.run(both())


def test_second_recording_waits_for_the_first():
    results = run_two_at_once({"speech_max_concurrent": 1, "speech_queue_seconds": 5}, delay_seconds=0.2)
    assert [type(result) for result in results] == [Transcription, Transcription]


def test_second_recording_gets_busy_when_the_wait_is_too_long():
    results = run_two_at_once({"speech_max_concurrent": 1, "speech_queue_seconds": 0.1}, delay_seconds=0.6)
    transcriptions = [result for result in results if isinstance(result, Transcription)]
    errors = [result for result in results if isinstance(result, AppError)]
    assert len(transcriptions) == 1 and len(errors) == 1
    assert errors[0].code == "SPEECH_BUSY" and errors[0].status_code == 429


def test_two_slots_serve_two_recordings_at_once():
    results = run_two_at_once({"speech_max_concurrent": 2, "speech_queue_seconds": 0.1}, delay_seconds=0.4)
    assert [type(result) for result in results] == [Transcription, Transcription]
