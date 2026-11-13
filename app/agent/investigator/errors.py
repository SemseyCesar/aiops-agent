"""Exceptions raised by the investigation agent."""


class AgentError(Exception):
    default_message = "Agent failed"

    def __init__(self, message: str | None = None):
        super().__init__(self.default_message if message is None else message)

class InvalidAgentOutput(AgentError):
    default_message = "Investigation model returned empty or invalid structured output"
