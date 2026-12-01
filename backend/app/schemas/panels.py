"""Side-panel data next to the chat: weather forecasts and hotels.

The data comes from what the local tools returned during a turn (get_forecast_weather in
classes/weather_services.py, search_hotels_google_maps in classes/google_services.py), not from the
concierge's text, so the panels show real values. Every tool result is validated here before it reaches the
browser: wrong types are rejected, texts and lists are capped, and links are kept only when they are http(s),
so a "javascript:" link can never reach the page.
"""

import datetime as dt
import uuid
from collections.abc import Mapping
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError, field_validator

MAX_FORECAST_DAYS = 31
MAX_HOTELS = 20
MAX_REVIEWS = 5
MAX_TEXT = 2000


def safe_url(value: Any) -> str | None:
    """The URL when it is an absolute http(s) URL, otherwise None."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    parts = urlsplit(value)
    if parts.scheme.lower() in ("http", "https") and parts.netloc and len(value) <= 2048:
        return value
    return None


def _short_text(value: Any, limit: int = MAX_TEXT) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] or None


class WeatherDay(BaseModel):
    """One day of the forecast. Accepts the Visual Crossing field names (tempmax, ...) and the API names."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    date: dt.date = Field(validation_alias=AliasChoices("datetime", "date"))
    temp_max: float | None = Field(None, validation_alias=AliasChoices("tempmax", "temp_max"))
    temp_min: float | None = Field(None, validation_alias=AliasChoices("tempmin", "temp_min"))
    feels_like: float | None = Field(None, validation_alias=AliasChoices("feelslike", "feels_like"))
    precip_mm: float | None = Field(None, ge=0, validation_alias=AliasChoices("precip", "precip_mm"))
    precip_probability: float | None = Field(
        None, ge=0, le=100, validation_alias=AliasChoices("precipprob", "precip_probability")
    )
    precip_types: list[str] = Field(default_factory=list, validation_alias=AliasChoices("preciptype", "precip_types"))
    wind_speed_kmh: float | None = Field(None, ge=0, validation_alias=AliasChoices("windspeed", "wind_speed_kmh"))
    conditions: str | None = None
    description: str | None = None
    sunrise: str | None = Field(None, max_length=8)
    sunset: str | None = Field(None, max_length=8)

    @field_validator("precip_types", mode="before")
    @classmethod
    def _none_to_list(cls, value: Any) -> Any:
        return value or []

    @field_validator("conditions", "description", mode="before")
    @classmethod
    def _cap_text(cls, value: Any) -> Any:
        return _short_text(value, 500)


class WeatherPanel(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    kind: Literal["weather"] = "weather"
    location: str = Field(min_length=1, max_length=200)
    resolved_address: str | None = Field(None, max_length=300)
    timezone: str | None = Field(None, max_length=64)
    days: list[WeatherDay] = Field(min_length=1, max_length=MAX_FORECAST_DAYS)


class HotelReview(BaseModel):
    model_config = ConfigDict(extra="ignore")

    rating: float | None = Field(None, ge=0, le=5)
    text: str = Field(min_length=1, max_length=1000)

    @field_validator("text", mode="before")
    @classmethod
    def _cap_text(cls, value: Any) -> Any:
        return _short_text(value, 1000)


class Hotel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=300)
    type: str | None = Field(None, max_length=100)
    address: str | None = Field(None, max_length=500)
    rating: float | None = Field(None, ge=0, le=5)
    reviews_count: int | None = Field(None, ge=0)
    price_level: str | None = Field(None, max_length=40)
    summary: str | None = None
    reviews: list[HotelReview] = Field(default_factory=list, max_length=MAX_REVIEWS)
    allows_dogs: bool | None = None
    good_for_children: bool | None = None
    parking: list[str] = Field(default_factory=list, max_length=10)
    website: str | None = None
    google_maps_url: str | None = None
    # True when the concierge's reply names the hotel: these are its picks among the search results
    recommended: bool = False

    @field_validator("website", "google_maps_url", mode="before")
    @classmethod
    def _only_http_links(cls, value: Any) -> str | None:
        return safe_url(value)

    @field_validator("summary", mode="before")
    @classmethod
    def _cap_summary(cls, value: Any) -> Any:
        return _short_text(value, 1000)

    @field_validator("reviews", mode="before")
    @classmethod
    def _cap_reviews(cls, value: Any) -> Any:
        return list(value or [])[:MAX_REVIEWS]


class HotelsPanel(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    kind: Literal["hotels"] = "hotels"
    city: str = Field(min_length=1, max_length=200)
    preferences: str | None = Field(None, max_length=500)
    note: str | None = Field(None, max_length=500)
    hotels: list[Hotel] = Field(min_length=1, max_length=MAX_HOTELS)


Panel = Annotated[WeatherPanel | HotelsPanel, Field(discriminator="kind")]


def build_weather_panel(arguments: Mapping[str, Any], result: Any) -> WeatherPanel | None:
    """The panel of one get_forecast_weather call; None when the tool reported an error.

    Raises ValidationError when the result does not look like a forecast.
    """
    if not isinstance(result, Mapping) or "error" in result:
        return None
    location = _short_text(arguments.get("location"), 200) or _short_text(result.get("address"), 200)
    return WeatherPanel(
        location=location or "?",
        resolved_address=_short_text(result.get("resolvedAddress"), 300),
        timezone=_short_text(result.get("timezone"), 64),
        days=result.get("days") or [],
    )


def build_hotels_panel(arguments: Mapping[str, Any], result: Any) -> HotelsPanel | None:
    """The panel of one search_hotels_google_maps call; None when the tool reported an error.

    A single hotel that does not validate is left out; the panel fails only when no hotel is left.
    """
    if not isinstance(result, Mapping) or "error" in result:
        return None
    hotels = []
    for raw_hotel in list(result.get("hotels") or [])[:MAX_HOTELS]:
        try:
            hotels.append(Hotel.model_validate(raw_hotel))
        except ValidationError:
            continue
    city = _short_text(result.get("city"), 200) or _short_text(arguments.get("city"), 200)
    return HotelsPanel(
        city=city or "?",
        preferences=_short_text(result.get("preferences"), 500),
        note=_short_text(result.get("note"), 500),
        hotels=hotels,
    )


# Tool name -> panel builder. The names must match the @tool functions in classes/.
PANEL_BUILDERS = {
    "get_forecast_weather": build_weather_panel,
    "search_hotels_google_maps": build_hotels_panel,
}


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def mark_recommended_hotels(panels: list[WeatherPanel | HotelsPanel], reply: str) -> None:
    """Mark the hotels whose names appear in the concierge's reply (the subagent's picks it passed on)."""
    normalized_reply = _normalize(reply)
    for panel in panels:
        if isinstance(panel, HotelsPanel):
            for hotel in panel.hotels:
                hotel.recommended = _normalize(hotel.name) in normalized_reply
