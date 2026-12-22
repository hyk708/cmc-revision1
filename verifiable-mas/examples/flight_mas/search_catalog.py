from typing import Annotated, Literal, Protocol

from pydantic import Field

from verifiable_mas.core import WireModel


class Flight(WireModel):
    candidate_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$")]
    origin: Literal["ICN"] = "ICN"
    destination: Literal["TAK"] = "TAK"
    round_trip_krw: Annotated[int, Field(gt=0)]


class SearchResult(WireModel):
    flights: Annotated[tuple[Flight, ...], Field(min_length=1, max_length=10000)]


class SearchSource(Protocol):
    def search(self) -> SearchResult: ...


class LocalFlightCatalogSource:
    def search(self) -> SearchResult:
        return SearchResult(
            flights=(
                Flight(candidate_id="ICN-TAK-1", round_trip_krw=236700),
                Flight(candidate_id="ICN-TAK-2", round_trip_krw=279000),
            )
        )
