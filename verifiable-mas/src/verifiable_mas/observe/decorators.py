from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from functools import wraps
from inspect import iscoroutinefunction
from typing import Concatenate, cast
from uuid import uuid4

from verifiable_mas.core import RunContext, TaskBinding

from .recorder import ScopeRecorder, ScopeSession


@contextmanager
def _capture(session: ScopeSession) -> Generator[ScopeSession, None, None]:
    capture = uuid4().hex
    store = session.recorder.witness_store
    store.begin_capture(capture)
    yield session
    store.finish_capture(capture)
    _ = session.close_scope()


@contextmanager
def observed_invocation(
    recorder: ScopeRecorder,
    task: TaskBinding,
    context: RunContext,
    execution_id: str,
    scope_id: str,
    operation: str,
    *,
    parent_scope_id: str,
    parent_declaration_digest: str,
    previous_scope_id: str | None = None,
    traceparent: str | None = None,
) -> Generator[ScopeSession, None, None]:
    session = recorder.open_invocation(
        task,
        context,
        execution_id,
        scope_id,
        operation,
        parent_scope_id=parent_scope_id,
        parent_declaration_digest=parent_declaration_digest,
        previous_scope_id=previous_scope_id,
        traceparent=traceparent,
    )
    with _capture(session) as active:
        yield active


def observed_scope(
    recorder: ScopeRecorder,
    task: TaskBinding,
    context: RunContext,
    execution_id: str,
    scope_id: str | Callable[[], str] | None = None,
    operation: str = "execute",
):
    """Inject the session as the first argument. Omit scope_id to allocate one per call."""

    def open_session() -> ScopeSession:
        identifier = scope_id() if callable(scope_id) else scope_id
        return recorder.open_execution(
            task,
            context,
            execution_id,
            uuid4().hex if identifier is None else identifier,
            operation,
        )

    def decorate[**P, R](func: Callable[Concatenate[ScopeSession, P], R]) -> Callable[P, R]:
        if iscoroutinefunction(func):
            async_func = cast(Callable[Concatenate[ScopeSession, P], Awaitable[object]], func)

            @wraps(func)
            async def asynchronous(*args: P.args, **kwargs: P.kwargs) -> object:
                with _capture(open_session()) as session:
                    return await async_func(session, *args, **kwargs)

            return cast(Callable[P, R], asynchronous)

        @wraps(func)
        def synchronous(*args: P.args, **kwargs: P.kwargs) -> R:
            with _capture(open_session()) as session:
                return func(session, *args, **kwargs)

        return synchronous

    return decorate
