"""Investigation failures independent of the HTTP transport."""

class AgentError(Exception):
    default_message = "Agent failed"

    def __init__(self, message: str | None = None):
        super().__init__(self.default_message if message is None else message)

class InvestigationError(Exception):
    default_message = "Investigation failed"

    def __init__(self, message: str | None = None):
        super().__init__(self.default_message if message is None else message)


class InvalidAgentOutput(AgentError):
    default_message = "Investigation model returned empty or invalid structured output"


class NamespaceNotAllowed(InvestigationError):
    default_message = "Incident namespace is not allowed"


class InvestigationTimedOut(InvestigationError):
    default_message = "Investigation or model operation timed out"


class InvestigationFailed(InvestigationError):
    default_message = "Investigation failed due to an internal error"
