"""Errors that `cape` reports to the user."""


class CapeError(RuntimeError):
    """A user-facing error: printed without a traceback."""


class ClusterUnreachable(CapeError):
    """The cluster did not answer (the connection failed or timed out). The Pool tries again next tick."""
