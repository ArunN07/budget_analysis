"""The solution on every panel: what is wrong, what to do about it, and what that brings.

One method per panel, named after its element id: chart-foo-bar -> s_chart_foo_bar. Each returns bad(...) or good(...).
Amounts come from the goal plan and the ledger, never from fixed text, so they change with the data.
"""

from app.solutions.future import FutureSolutions
from app.solutions.lab import LabSolutions
from app.solutions.life import LifeSolutions
from app.solutions.money import MoneySolutions


class Solutions(MoneySolutions, FutureSolutions, LifeSolutions, LabSolutions):
    """Everything together; mixed into _PanelNotes."""


__all__ = ["Solutions"]
