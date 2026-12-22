import socket
from typing import Never

import pytest


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_args: object, **_kwargs: object) -> Never:
        raise RuntimeError("network_forbidden_in_offline_verifier")

    monkeypatch.setattr(socket, "socket", forbidden)
