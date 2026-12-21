"""Agent EthanHunt: trace-driven optimization for AI agents."""

from .instrument import AgentHuntCallbackHandler, TraceRecorder, trace_llm

__version__ = "0.1.0"
__all__ = ["AgentHuntCallbackHandler", "TraceRecorder", "trace_llm"]
