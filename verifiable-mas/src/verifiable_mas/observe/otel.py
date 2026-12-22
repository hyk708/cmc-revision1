from opentelemetry.logs import Logger, LoggerProvider
from opentelemetry.trace import Tracer, TracerProvider
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from verifiable_mas.core import ScopeDescriptor, checkpoint_digest

from .recorder import RecordedEvent


class OtelExportSink:
    def __init__(
        self, logger_provider: LoggerProvider, *, tracer_provider: TracerProvider | None = None
    ) -> None:
        self._logger: Logger = logger_provider.get_logger("verifiable_mas.observe")
        self._tracer: Tracer | None = (
            tracer_provider.get_tracer("verifiable_mas.observe") if tracer_provider else None
        )

    def on_event_recorded(
        self, scope: ScopeDescriptor, record: RecordedEvent, *, traceparent: str | None = None
    ) -> None:
        context = (
            TraceContextTextMapPropagator().extract({"traceparent": traceparent})
            if traceparent
            else None
        )
        attributes = {
            "vmas.task_id": scope.task.task_id,
            "vmas.scope_id": scope.scope_id,
            "vmas.event_id": record.event.event_id,
            "vmas.commitment": record.event.raw_commitment,
        }
        if record.checkpoint is not None:
            attributes["vmas.checkpoint_digest"] = checkpoint_digest(record.checkpoint)
        name = "vmas." + record.event.kind.value
        self._logger.emit(event_name=name, context=context, attributes=attributes)
        if self._tracer is not None:
            self._tracer.start_span(name, context=context, attributes=attributes).end()
