from collections import defaultdict
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from ctypes import c_longlong
from enum import IntEnum
from multiprocessing import get_context
from multiprocessing.sharedctypes import SynchronizedArray
from sys import monitoring
from threading import get_ident
from time import perf_counter_ns
from types import CodeType

from verifiable_mas.anchor import EvmIntegrityRegistryBackend
from verifiable_mas.observe import ScopeSession
from verifiable_mas.verify import verify_all

from .llm import MockLLMClient, OpenAICompatClient


class Stage(IntEnum):
    LLM = 0
    RECORD = 1
    ANCHOR = 2
    VERIFY = 3


class StageTimings:
    """Accumulate exclusive elapsed nanoseconds in all processes serving this run."""

    def __init__(self) -> None:
        self.nanoseconds: SynchronizedArray[int] = get_context("spawn").Array(
            c_longlong, len(Stage)
        )

    def milliseconds(self, stage: Stage) -> float:
        return self.nanoseconds[stage] / 1_000_000

    @contextmanager
    def watch(
        self, publisher: CodeType = EvmIntegrityRegistryBackend.publish_checkpoint.__code__
    ) -> Generator[None]:
        stages = {
            MockLLMClient.complete.__code__: Stage.LLM,
            OpenAICompatClient.complete.__code__: Stage.LLM,
            ScopeSession.record_event.__code__: Stage.RECORD,
            ScopeSession.record_exchange.__code__: Stage.RECORD,
            ScopeSession.close_scope.__code__: Stage.RECORD,
            ScopeSession.seal_and_close.__code__: Stage.RECORD,
            publisher: Stage.ANCHOR,
            verify_all.__code__: Stage.VERIFY,
        }
        stacks: defaultdict[int, list[tuple[int, int]]] = defaultdict(list)

        def enter(_code: CodeType, _offset: int) -> None:
            stacks[get_ident()].append((perf_counter_ns(), 0))

        def leave(code: CodeType, _offset: int, _result: object) -> None:
            end = perf_counter_ns()
            stack = stacks[get_ident()]
            start, nested = stack.pop()
            elapsed = end - start
            with self.nanoseconds.get_lock():
                self.nanoseconds[stages[code]] += elapsed - nested
            if stack:
                parent_start, parent_nested = stack[-1]
                stack[-1] = (parent_start, parent_nested + elapsed)

        def unwind(code: CodeType, offset: int, exc: BaseException) -> None:
            if code in stages:
                leave(code, offset, exc)

        tool_id = next(i for i in (3, 4, monitoring.PROFILER_ID) if monitoring.get_tool(i) is None)
        with ExitStack() as cleanup:
            monitoring.use_tool_id(tool_id, "flight policy benchmark")
            _ = cleanup.callback(monitoring.free_tool_id, tool_id)
            events = monitoring.events
            for event, callback in (
                (events.PY_START, enter),
                (events.PY_RETURN, leave),
                (events.PY_UNWIND, unwind),
            ):
                _ = monitoring.register_callback(tool_id, event, callback)
                _ = cleanup.callback(monitoring.register_callback, tool_id, event, None)
            monitoring.set_events(tool_id, events.PY_UNWIND)
            _ = cleanup.callback(monitoring.set_events, tool_id, 0)
            for code in stages:
                monitoring.set_local_events(tool_id, code, events.PY_START | events.PY_RETURN)
                _ = cleanup.callback(monitoring.set_local_events, tool_id, code, 0)
            yield
