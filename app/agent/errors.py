"""Errors shared by the call session and the model adapters."""


class AgentUnavailable(Exception):
    """The language model cannot be used: credentials are missing or invalid."""


class ModelCallFailed(Exception):
    """No model answered in time (overloaded, rate limited, network). The session hands the call to a person."""
