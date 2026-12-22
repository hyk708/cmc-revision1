import asyncio
import json
from base64 import urlsafe_b64decode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import token_urlsafe
from threading import Thread

import pytest
from pydantic import BaseModel

from verifiable_mas.core import CallContext, RunContext, Verdict

from ..attacks import Scenario
from ..llm import LLMMessage, OpenAICompatClient, ProviderRegistration
from ..runner import run_case
from ..search_catalog import SearchResult


class _Completion(BaseModel):
    model: str
    temperature: float
    messages: list[LLMMessage]


class _Scrape(BaseModel):
    url: str
    formats: list[str]
    waitFor: int | None = None
    onlyMainContent: bool | None = None


_OUTBOUND = (
    "From 291,000 South Korean won round trip total. Nonstop. Leaves Incheon International "
    "Airport at 9:00 AM and arrives at Takamatsu Airport at 10:45 AM. Select flight"
)
_RETURN = (
    "From 312,400 South Korean won round trip total. Nonstop. Leaves TAK at 2:00 PM "
    "and arrives at ICN at 3:45 PM. Select flight"
)


@pytest.mark.parametrize("registered", [False, True])
@pytest.mark.parametrize("label,price", [(None, 238000), (_OUTBOUND, 291000), (_RETURN, 312400)])
def test_compatible_llm_and_firecrawl_over_http(
    monkeypatch: pytest.MonkeyPatch, registered: bool, label: str | None, price: int
) -> None:
    requests: list[tuple[str, bytes, str | None]] = []
    context = RunContext(run_id="provider", policy_id="test", policy_version=1)
    registration = ProviderRegistration(context=context, logical_request_id="test-request-1")
    call_headers: list[str | None] = []
    credential = token_urlsafe(24)
    choice_id = sha256(label.encode()).hexdigest() if label else "from-listing"
    expected_ids = [choice_id]
    if label:
        other_route = _OUTBOUND.replace("Takamatsu", "Haneda")
        same_price = label.replace("Nonstop.", "One stop.")
        expected_ids.append(sha256(same_price.encode()).hexdigest())
        listing = "".join(
            f"<button aria-label='{item}'></button>"
            for item in (other_route, label, same_price, label)
        )
    else:
        listing = (
            "<article data-origin='ICN' data-destination='TAK' data-candidate-id='from-listing' "
            "data-round-trip-krw='238000'></article>"
        )

    class Endpoint(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["content-length"]))
            requests.append((self.path, raw, self.headers.get("authorization")))
            call_headers.append(self.headers.get("x-mas-call-context"))
            if self.path == "/v2/scrape":
                body = json.dumps({"success": True, "data": {"html": listing}}).encode()
            elif self.path == "/v1/chat/completions":
                body = json.dumps({"choices": [{"message": {"content": choice_id}}]}).encode()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            _ = self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        listing_url = (
            "https://www.google.com/travel/flights?q=Flights+from+ICN+to+TAK+on+2027-02-19"
            if label
            else "https://example.test/icn-tak"
        )
        monkeypatch.setenv("VMAS_FIRECRAWL_URL", url)
        monkeypatch.setenv("VMAS_FLIGHT_LISTING_URL", listing_url)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            run = asyncio.run(
                run_case(
                    Scenario.NORMAL,
                    search_source="firecrawl",
                    llm=OpenAICompatClient(
                        url + "/v1",
                        "integration-model",
                        credential,
                        registration=registration if registered else None,
                    ),
                )
            )
        finally:
            server.shutdown()
            thread.join()
    assert [r[0] for r in requests] == ["/v2/scrape", "/v1/chat/completions"]
    page = _Scrape.model_validate_json(requests[0][1])
    assert page.url == listing_url and page.formats == ["html"]
    assert (page.waitFor, page.onlyMainContent) == ((10000, False) if label else (None, None))
    completion = _Completion.model_validate_json(requests[1][1])
    assert completion.model == "integration-model" and completion.temperature == 0
    assert requests[0][2] is None and requests[1][2] == f"Bearer {credential}"
    if registered:
        calls: list[CallContext] = []
        for header in call_headers:
            assert header is not None and "=" not in header
            call = CallContext.model_validate_json(
                urlsafe_b64decode(header + "=" * (-len(header) % 4))
            )
            assert call.context == context and call.logical_request_id == "test-request-1"
            calls.append(call)
        scrape, completion_call = calls
        assert scrape.call_id != completion_call.call_id
        assert scrape.attempt_id != completion_call.attempt_id
    else:
        assert call_headers == [None, None]
    flights = SearchResult.model_validate_json(completion.messages[-1].content).flights
    assert [f.candidate_id for f in flights] == expected_ids
    assert all(f.round_trip_krw == price for f in flights)
    assert (
        run.report.v_claim.status
        == run.report.v_hist.status
        == run.report.v_bind.status
        == Verdict.VERIFIED
    )
