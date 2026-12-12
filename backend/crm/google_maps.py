import json
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests

from crm.models import CrmOrder, ResolvedGoogleAddress

_YANDEX_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/139.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_SHORT_MAPS_HEADERS = {
    "User-Agent": "curl/8.7.1",
    "Accept-Language": "en-US,en;q=0.9",
}

_COORDINATE_PATTERNS = [
    r'"coordinates"\s*:\s*\[\s*'
    r"(-?\d+(?:\.\d+)?)\s*,\s*"
    r"(-?\d+(?:\.\d+)?)\s*\]",
    r'"coords"\s*:\s*\[\s*'
    r"(-?\d+(?:\.\d+)?)\s*,\s*"
    r"(-?\d+(?:\.\d+)?)\s*\]",
    r"\[\s*"
    r"(4[0-9](?:\.\d+)?)\s*,\s*"
    r"(4[0-9](?:\.\d+)?)\s*\]",
]

_FLOAT_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_ADDRESS_URL_RE = re.compile(r"https?://[^\s]+", re.I)
_AT_COORDS_RE = re.compile(r"/@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")
_BANG_COORDS_RE = re.compile(r"!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)")
_PICKUP_ADDRESS = "самовывоз"

SWEET_CHILL_COORDS = (41.6211876, 41.6142691)


def cached_google_maps_url(address: str) -> str | None:
    cached = ResolvedGoogleAddress.objects.filter(address=address).first()
    if cached:
        return cached.google_url
    return None


def _google_url(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"


def _unwrap_instagram_url(url: str) -> str:
    parsed_url = urlparse(url)
    if parsed_url.hostname != "l.instagram.com":
        return url
    return parse_qs(parsed_url.query)["u"][0]


def _unwrap_google_consent_url(url: str) -> str:
    parsed_url = urlparse(url)
    if parsed_url.hostname != "consent.google.com":
        return url
    return parse_qs(parsed_url.query)["continue"][0]


def _is_google_short_maps_url(url: str) -> bool:
    parsed_url = urlparse(url)
    hostname = parsed_url.hostname
    if hostname == "maps.app.goo.gl":
        return True
    return hostname == "goo.gl" and parsed_url.path.startswith("/maps")


def _is_expanded_google_maps_url(url: str) -> bool:
    parsed_url = urlparse(url)
    hostname = parsed_url.hostname or ""
    if hostname in {"google.com", "maps.google.com"} or hostname.endswith(".google.com"):
        return parsed_url.path.startswith("/maps")
    if hostname.startswith("www.google.") or hostname.startswith("maps.google."):
        return parsed_url.path.startswith("/maps")
    return hostname.startswith("google.") and parsed_url.path.startswith("/maps")


def google_maps_place_name(url: str) -> str | None:
    parsed_url = urlparse(url)
    place = re.search(r"/maps/place/([^/@]+)", parsed_url.path)
    if place:
        name = unquote(place.group(1).replace("+", " ")).strip()
        if name:
            return name
    values = parse_qs(parsed_url.query).get("q")
    if not values:
        return None
    name = values[0].strip()
    if not name or _parse_lat_lng_csv(name):
        return None
    return name


def unwrap_maps_url(address: str) -> str:
    extracted = extract_address_url(address)
    if extracted is None:
        return address
    maps_url = _unwrap_instagram_url(extracted)
    if maps_url == extracted and not _is_google_short_maps_url(maps_url):
        return address
    r = requests.get(
        maps_url,
        headers=_SHORT_MAPS_HEADERS,
        timeout=20,
        allow_redirects=True,
    )
    r.raise_for_status()
    expanded = _unwrap_google_consent_url(r.url)
    if not _is_expanded_google_maps_url(expanded):
        return address
    parts = []
    if address != extracted:
        parts.append(address)
    place_name = google_maps_place_name(expanded)
    if place_name:
        parts.append(place_name)
    parts.append(expanded)
    return "\n".join(parts)


def _is_google_maps_url(url: str) -> bool:
    parsed_url = urlparse(url)
    return parsed_url.hostname in {
        "google.com",
        "www.google.com",
        "maps.google.com",
    } and parsed_url.path.startswith("/maps")


def _google_url_from_lon_lat(lon: float, lat: float) -> str | None:
    if 40 < lat < 44 and 39 < lon < 47:
        return _google_url(lat, lon)
    return None


def _georgian_lat_lng(lat: float, lng: float) -> tuple[float, float] | None:
    if 40 < lat < 44 and 39 < lng < 47:
        return lat, lng
    return None


def _parse_lat_lng_csv(value: str) -> tuple[float, float] | None:
    parts = unquote(value).split(",")
    if len(parts) < 2:
        return None
    lat_raw = parts[0].strip()
    lng_raw = parts[1].strip()
    if not _FLOAT_RE.fullmatch(lat_raw) or not _FLOAT_RE.fullmatch(lng_raw):
        return None
    return _georgian_lat_lng(float(lat_raw), float(lng_raw))


def extract_address_url(address: str) -> str | None:
    match = _ADDRESS_URL_RE.search(address)
    if match is None:
        return None
    return match.group(0).rstrip(".,);]")


def coords_from_google_url(url: str) -> tuple[float, float] | None:
    bang = _BANG_COORDS_RE.search(url)
    if bang:
        pair = _georgian_lat_lng(float(bang.group(1)), float(bang.group(2)))
        if pair:
            return pair
    parsed_url = urlparse(url)
    query = parse_qs(parsed_url.query)
    for key in ("query", "q"):
        values = query.get(key)
        if not values:
            continue
        pair = _parse_lat_lng_csv(values[0])
        if pair:
            return pair
    at = _AT_COORDS_RE.search(unquote(parsed_url.path))
    if at:
        return _georgian_lat_lng(float(at.group(1)), float(at.group(2)))
    return None


def is_bakery_pickup_address(address: str) -> bool:
    return address.strip().casefold() == _PICKUP_ADDRESS


def coords_for_address(address: str, cached_google_url: str | None) -> tuple[float, float] | None:
    if cached_google_url:
        cached_pair = coords_from_google_url(cached_google_url)
        if cached_pair:
            return cached_pair
    embedded = extract_address_url(address)
    if embedded:
        return coords_from_google_url(embedded)
    return None


def coords_for_map_order(
    address: str,
    fulfillment_type: str,
    cached_google_url: str | None,
) -> tuple[float, float] | None:
    if fulfillment_type == CrmOrder.FULFILLMENT_PICKUP or is_bakery_pickup_address(address):
        return SWEET_CHILL_COORDS
    if not address:
        return None
    return coords_for_address(address, cached_google_url)


def _parse_lon_lat_csv(value: str) -> tuple[float, float] | None:
    parts = unquote(value).split(",")
    if len(parts) < 2:
        return None
    return float(parts[0]), float(parts[1])


def _coords_from_url(url: str) -> str | None:
    query = parse_qs(urlparse(url).query)
    for key in ("pt", "ll"):
        values = query.get(key)
        if not values:
            continue
        pair = _parse_lon_lat_csv(values[0])
        if pair is None:
            continue
        google_url = _google_url_from_lon_lat(pair[0], pair[1])
        if google_url:
            return google_url
    return None


def _coords_from_state_view(html: str) -> str | None:
    match = re.search(
        r'<script type="application/json" class="state-view">(.*?)</script>',
        html,
        re.S,
    )
    if not match:
        return None
    data = json.loads(match.group(1))
    placemarks = data.get("placemarks")
    if not placemarks:
        return None
    points = placemarks.get("points")
    if not points:
        return None
    coordinates = points[0]["coordinates"]
    return _google_url_from_lon_lat(float(coordinates[0]), float(coordinates[1]))


def _coords_from_html_pt(html: str) -> str | None:
    match = re.search(r"pt=([0-9.]+(?:,|%2C)[0-9.]+)", html)
    if not match:
        return None
    pair = _parse_lon_lat_csv(match.group(1))
    if pair is None:
        return None
    return _google_url_from_lon_lat(pair[0], pair[1])


def _coords_from_html_patterns(html: str) -> str | None:
    for pattern in _COORDINATE_PATTERNS:
        match = re.search(pattern, html)
        if match:
            google_url = _google_url_from_lon_lat(
                float(match.group(1)),
                float(match.group(2)),
            )
            if google_url:
                return google_url
    return None


def yandex_url_to_google_url(yandex_url: str) -> str:
    maps_url = _unwrap_instagram_url(yandex_url)
    r = requests.get(
        maps_url,
        headers=_YANDEX_FETCH_HEADERS,
        timeout=20,
        allow_redirects=True,
    )
    r.raise_for_status()
    resolved_url = _unwrap_google_consent_url(r.url)
    if _is_google_maps_url(resolved_url):
        return resolved_url
    from_url = _coords_from_url(resolved_url)
    if from_url:
        return from_url
    from_state = _coords_from_state_view(r.text)
    if from_state:
        return from_state
    from_pt = _coords_from_html_pt(r.text)
    if from_pt:
        return from_pt
    from_html = _coords_from_html_patterns(r.text)
    if from_html:
        return from_html
    raise ValueError("Could not find coordinates in Yandex Maps response")


def resolve_google_maps_url(address: str, yandex_url: str) -> str:
    cached = cached_google_maps_url(address)
    if cached:
        return cached
    google_url = yandex_url_to_google_url(yandex_url)
    ResolvedGoogleAddress.objects.create(address=address, google_url=google_url)
    return google_url
