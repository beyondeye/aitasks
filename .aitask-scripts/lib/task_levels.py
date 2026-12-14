"""Canonical task level enums. Single Python source of truth — mirror of
TASK_LEVELS / TASK_PRIORITY_LEVELS in .aitask-scripts/lib/task_utils.sh.

- ``LEVELS`` (high/medium/low) is shared by effort and the two risk fields
  (risk_code_health, risk_goal_achievement).
- ``PRIORITY_LEVELS`` is the task ``priority`` enum: five levels (t2523). The
  three original names keep their meaning, so existing task files stay valid.
"""

LEVELS = ("high", "medium", "low")            # canonical, severity-descending
LEVELS_ASCENDING = ("low", "medium", "high")  # ascending, for UI pickers

PRIORITY_LEVELS = ("high", "medium-high", "medium", "medium-low", "low")
PRIORITY_LEVELS_ASCENDING = tuple(reversed(PRIORITY_LEVELS))
#: Ordinal rank, low=0 … high=4. Ranking consumers read this instead of
#: hand-writing their own map, so a new level cannot be silently mis-ranked.
PRIORITY_RANK = {level: i for i, level in enumerate(PRIORITY_LEVELS_ASCENDING)}


def is_valid_level(value: str) -> bool:
    """Return True if ``value`` is a valid effort / risk level."""
    return value in LEVELS


def is_valid_priority(value: str) -> bool:
    """Return True if ``value`` is a valid task priority."""
    return value in PRIORITY_LEVELS
