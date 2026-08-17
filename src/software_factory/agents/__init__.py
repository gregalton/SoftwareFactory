"""The factory roster."""

from .base import Agent, AgentResult
from .coder import Coder
from .engineer import Engineer
from .factory_manager import FactoryManager
from .planner import Planner
from .reviewer import Reviewer
from .test_writer import TestWriter

AGENT_CLASSES = {
    "factory_manager": FactoryManager,
    "planner": Planner,
    "test_writer": TestWriter,
    "coder": Coder,
    "reviewer": Reviewer,
    "engineer": Engineer,
}

__all__ = [
    "AGENT_CLASSES",
    "Agent",
    "AgentResult",
    "Coder",
    "Engineer",
    "FactoryManager",
    "Planner",
    "Reviewer",
    "TestWriter",
]
