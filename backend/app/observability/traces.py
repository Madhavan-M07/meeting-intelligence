"""One log line per answered question. Ids, the route, the model and numbers only: never the
question or transcript text, which may be confidential (CLAUDE.md, guardrails).
"""

import logging

from app.domain.trace import QueryTrace

logger = logging.getLogger("app.query_trace")


def log_trace(trace: QueryTrace) -> None:
    # Details go in the message: no log formatter is configured, so `extra` alone is not shown.
    latency = " ".join(f"{stage}={ms}" for stage, ms in trace.latency_ms.items())
    logger.info(
        "query trace %s: route=%s model=%s hits=%d context_lines=%d answered=%s "
        "citations=%d invalid=%d latency_ms[%s]",
        trace.id,
        trace.route,
        trace.answer_model or "none",
        len(trace.retrieved),
        trace.context_lines,
        trace.answered,
        trace.citations,
        trace.invalid_citations,
        latency,
        extra={"trace_id": str(trace.id), "route": str(trace.route)},
    )
