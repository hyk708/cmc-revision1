from hashlib import sha256
from typing import cast

from fastapi import FastAPI, HTTPException, Request

from verifiable_mas.core import EventSigningKey, canonical_bytes
from verifiable_mas.observe import ScopeSession
from verifiable_mas.verify import ExternalObservation

from .facts import (
    ConfirmationDocument,
    InboxFact,
    ObservationScope,
    TicketFact,
    observation_bytes,
    payload,
)
from .search_catalog import Flight


def session_for(request: Request) -> ScopeSession:
    session = cast(object, request.scope["state"]["vmas_session"])
    if not isinstance(session, ScopeSession):
        raise TypeError("route requires VMAS middleware")
    return session


def sign_fact(key: EventSigningKey, kind: str, fact: ObservationScope) -> ExternalObservation:
    obs = ExternalObservation(
        observer_id=key.observer.observer_id,
        key_id=key.key_id,
        kind=kind,
        payload=payload(fact),
        signature_hex="00" * 64,
    )
    return obs.model_copy(
        update={"signature_hex": key.private_key.sign(observation_bytes(obs)).hex()}
    )


def seller_app(key: EventSigningKey, observations: list[ExternalObservation]) -> FastAPI:
    app = FastAPI()

    @app.post("/bookings/issue")
    async def issue(request: Request, flight: Flight) -> ExternalObservation:
        scope = session_for(request).scope
        if scope.parent_scope_id != "booking":
            raise HTTPException(400, "unexpected booking scope")
        ticket = (
            "TKT-" + sha256(scope.execution_id.encode() + canonical_bytes(flight)).hexdigest()[:20]
        )
        observation = sign_fact(
            key,
            "seller_ticket_issuance",
            TicketFact(
                task=scope.task,
                context=scope.context,
                execution_id=scope.execution_id,
                ticket_id=ticket,
            ),
        )

        observations.append(observation)
        return observation

    return app


def inbox_app(key: EventSigningKey, observations: list[ExternalObservation]) -> FastAPI:
    app = FastAPI()
    documents: dict[str, dict[str, ConfirmationDocument]] = {}
    closed: set[str] = set()

    def observe(
        request: Request, operation: str, document: ConfirmationDocument | None = None
    ) -> ExternalObservation:
        scope = session_for(request).scope
        run = scope.execution_id
        if scope.parent_scope_id != "booking":
            raise HTTPException(400, "unexpected booking scope")
        docs = documents.setdefault(run, {})
        if document is not None:
            if run in closed:
                raise HTTPException(409, "inbox closed")
            if document.execution_id != run:
                raise HTTPException(400, "document belongs to another execution")
            docs[document.digest()] = document
        if operation == "close":
            closed.add(run)
        fact = InboxFact(
            task=scope.task,
            context=scope.context,
            execution_id=run,
            documents=tuple(sorted(docs)),
            closed=run in closed,
        )
        observation = sign_fact(
            key, "inbox_receipt" if operation == "deliver" else "inbox_snapshot", fact
        )

        observations.append(observation)
        return observation

    @app.post("/inbox/deliver")
    async def deliver(request: Request, document: ConfirmationDocument) -> ExternalObservation:
        return observe(request, "deliver", document)

    @app.post("/inbox/close")
    async def close(request: Request) -> ExternalObservation:
        return observe(request, "close")

    @app.get("/inbox/snapshot")
    async def snapshot(request: Request) -> ExternalObservation:
        return observe(request, "snapshot")

    return app
