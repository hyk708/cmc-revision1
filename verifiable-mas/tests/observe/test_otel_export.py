from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from verifiable_mas.core import EventKind, checkpoint_digest, event_digest
from verifiable_mas.observe.otel import OtelExportSink

from .conftest import CONTEXT, TASK, TRACE, recorder


def test_correlated_export() -> None:
    provider = LoggerProvider(shutdown_on_exit=False)
    exporter = InMemoryLogRecordExporter()
    provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
    tracer = TracerProvider(shutdown_on_exit=False)
    spans = InMemorySpanExporter()
    tracer.add_span_processor(SimpleSpanProcessor(spans))
    session = recorder(sinks=(OtelExportSink(provider, tracer_provider=tracer),)).open_execution(
        TASK, CONTEXT, "exec", "scope", "work"
    )
    record = session.record_event(EventKind.PROCESS, b"private", traceparent=TRACE)
    log = exporter.get_finished_logs()[-1].log_record
    assert log.trace_id == int(TRACE.split("-")[1], 16)
    assert log.span_id == int(TRACE.split("-")[2], 16)
    assert record.checkpoint is not None
    assert log.attributes == {
        "vmas.task_id": "task",
        "vmas.scope_id": "scope",
        "vmas.event_id": record.event.event_id,
        "vmas.commitment": record.event.raw_commitment,
        "vmas.checkpoint_digest": checkpoint_digest(record.checkpoint),
    }
    assert record.receipt.event_commitment == event_digest(record.event)
    assert TRACE not in record.event.model_dump_json()
    span = spans.get_finished_spans()[-1]
    assert span.parent is not None
    assert (span.parent.trace_id, span.parent.span_id) == (log.trace_id, log.span_id)
    assert span.attributes == log.attributes
    tracer.shutdown()
    provider.shutdown()
