"""Multi-agent definitions (Router, Analyst, Validator, Presenter)."""

from analytics_assistant.agents.analyst_agent import (
    AnalystOutput,
    build_analyst_agent,
    build_analyst_task,
)
from analytics_assistant.agents.presenter_agent import (
    PresenterOutput,
    build_presenter_agent,
    build_presenter_task,
)
from analytics_assistant.agents.router_agent import (
    RouterDecision,
    build_router_agent,
    build_router_task,
)
from analytics_assistant.agents.validator_agent import (
    ValidatorDecision,
    build_validator_agent,
    build_validator_task,
)

__all__ = [
    "AnalystOutput",
    "PresenterOutput",
    "RouterDecision",
    "ValidatorDecision",
    "build_analyst_agent",
    "build_analyst_task",
    "build_presenter_agent",
    "build_presenter_task",
    "build_router_agent",
    "build_router_task",
    "build_validator_agent",
    "build_validator_task",
]
