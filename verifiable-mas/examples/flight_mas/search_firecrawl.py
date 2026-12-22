import os
import re
from hashlib import sha256

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel

from .llm import ProviderRegistration
from .search_catalog import Flight, SearchResult

_GOOGLE_FARE = re.compile(
    r"^From ([\d,]+) South Korean won round trip total\..*?\bLeaves (?P<departure>.*?)\barrives at (?P<arrival>[^.]*)",
    re.IGNORECASE,
)
_INCHEON = re.compile(r"\b(?:Incheon|ICN)\b", re.IGNORECASE)
_TAKAMATSU = re.compile(r"\b(?:Takamatsu|TAK)\b", re.IGNORECASE)


class _Page(BaseModel):
    html: str


class _Scrape(BaseModel):
    success: bool
    data: _Page


class FirecrawlFlightSource:
    """Read advertised ICN–TAK round-trip fares from a configured flight listing."""

    def __init__(self, registration: ProviderRegistration | None = None) -> None:
        self.registration: ProviderRegistration | None = registration

    def search(self) -> SearchResult:
        endpoint = os.environ["VMAS_FIRECRAWL_URL"].rstrip("/") + "/v2/scrape"
        listing_url = os.environ["VMAS_FLIGHT_LISTING_URL"]
        listing = httpx.URL(listing_url)
        options: dict[str, object] = {"url": listing_url, "formats": ["html"], "maxAge": 0}
        if listing.host in {"google.com", "www.google.com"} and (
            listing.path == "/travel/flights" or listing.path.startswith("/travel/flights/")
        ):
            options.update(waitFor=10000, onlyMainContent=False)
        headers: dict[str, str] = {}
        if self.registration is not None:
            headers["x-mas-call-context"] = self.registration.new_call_header()
        response = httpx.post(
            endpoint,
            headers=headers,
            json=options,
            timeout=90,
            trust_env=httpx.URL(endpoint).host not in {"localhost", "127.0.0.1", "::1"},
        )
        _ = response.raise_for_status()
        page = _Scrape.model_validate_json(response.content)
        if not page.success:
            raise ValueError("Firecrawl scrape failed")
        html = BeautifulSoup(page.data.html, "html.parser")
        flights: list[Flight] = []
        for row in html.select(
            '[data-origin="ICN"][data-destination="TAK"][data-candidate-id][data-round-trip-krw]'
        ):
            flights.append(
                Flight(
                    candidate_id=str(row["data-candidate-id"]),
                    round_trip_krw=int(str(row["data-round-trip-krw"]).replace(",", "")),
                )
            )
        if not flights:
            labels = dict.fromkeys(
                str(row["aria-label"]) for row in html.select('[aria-label$="Select flight"]')
            )
            for label in labels:
                match = _GOOGLE_FARE.match(label)
                if match and (
                    (_INCHEON.search(match["departure"]) and _TAKAMATSU.search(match["arrival"]))
                    or (_TAKAMATSU.search(match["departure"]) and _INCHEON.search(match["arrival"]))
                ):
                    flights.append(
                        Flight(
                            candidate_id=sha256(label.encode()).hexdigest(),
                            round_trip_krw=int(match[1].replace(",", "")),
                        )
                    )
        if not flights:
            raise ValueError("No supported ICN–TAK round-trip fares in scraped HTML")
        return SearchResult(flights=tuple(flights))
