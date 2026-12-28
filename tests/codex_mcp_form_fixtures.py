"""Codex 0.179.0 MCP forms that the one-row footer pattern did not match.

Captured live with `capture-pane -p` on 2026-12-28. The server was the
framework's own `aitask_questions`. ``OPEN_FORMS`` holds the last rows of each
screen, verbatim; the names give the pane width, and "short pane" means that
Codex could not show every option. The two whole forms start at their header.
"""
from __future__ import annotations

OPEN_FORMS: dict[str, str] = {
    "field 1, 120 columns": (
        "\n"
        "  oth\n"
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer | ←/→ to navigate fields | f6 to decline | esc to cancel\n"),
    "field 1, 80 columns": (
        "  oth\n"
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer | ←/→ to navigate fields | f6 to decline\n"
        "  esc to cancel\n"),
    "field 1, 60 columns": (
        "  oth\n"
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer | ←/→ to navigate fields\n"
        "  f6 to decline | esc to cancel\n"),
    "field 1, 48 columns": (
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields | f6 to decline\n"
        "  esc to cancel\n"),
    "field 1, 40 columns": (
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline | esc to cancel\n"),
    "field 1, 30 columns": (
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "field 2, 120 columns": (
        "\n"
        "  Notes or your own answer\n"
        "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter your own answer.\n"
        "  ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
        "  enter to submit all | ^p / ^n change field | f6 to decline | esc to cancel\n"),
    "field 2, 80 columns": (
        "  Notes or your own answer\n"
        "  If you picked a listed option, enter a note or type none to continue. If you\n"
        "  picked Other, enter your own answer.\n"
        "  ────────────────────────────────────────────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ────────────────────────────────────────────────────────────────────────────\n"
        "  enter to submit all | ^p / ^n change field | f6 to decline | esc to cancel\n"),
    "field 2, 60 columns": (
        "  If you picked a listed option, enter a note or type none\n"
        "  to continue. If you picked Other, enter your own answer.\n"
        "  ────────────────────────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ────────────────────────────────────────────────────────\n"
        "  enter to submit all | ^p / ^n change field\n"
        "  f6 to decline | esc to cancel\n"),
    "field 2, 48 columns": (
        "  or type none to continue. If you picked\n"
        "  Other, enter your own answer.\n"
        "  ────────────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ────────────────────────────────────────────\n"
        "  enter to submit all | ^p / ^n change field\n"
        "  f6 to decline | esc to cancel\n"),
    "field 2, 40 columns": (
        "  own answer.\n"
        "  ────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ────────────────────────────────────\n"
        "  enter to submit all\n"
        "  ^p / ^n change field | f6 to decline\n"
        "  esc to cancel\n"),
    "field 2, 30 columns": (
        "  ──────────────────────────\n"
        "  › Type your answer\n"
        "  ──────────────────────────\n"
        "  enter to submit all\n"
        "  ^p / ^n change field\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "field 2 with typed text": (
        "  If you picked a listed option, enter a note or type none\n"
        "  to continue. If you picked Other, enter your own answer.\n"
        "  ────────────────────────────────────────────────────────\n"
        "  › my own words\n"
        "  ────────────────────────────────────────────────────────\n"
        "  enter to submit all | ^p / ^n change field\n"
        "  f6 to decline | esc to cancel\n"),
    "error, 60 columns": (
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields before submitting.\n"
        "  enter to submit answer | ←/→ to navigate fields\n"
        "  f6 to decline | esc to cancel\n"),
    "error, 120 columns": (
        "  oth\n"
        "  Pick or type\n"
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields before submitting. | enter to submit answer | ←/→ to navigate fields | f6 to decline\n"
        "  esc to cancel\n"),
    "error, 26 columns": (
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "error, 30 columns": (
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields bef\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "error, 36 columns": (
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields before su\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline | esc to cancel\n"),
    "error, 40 columns": (
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields before submit\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline | esc to cancel\n"),
    "error, 44 columns": (
        "  › 1. Blue\n"
        "    2. Green\n"
        "    3. Other\n"
        "  Answer required fields before submitting\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields | f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, field 1, 60 columns": (
        "  to continue. If you picked Other, enter your own answer.\n"
        "\n"
        "  oth\n"
        "  Pick or type\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to submit answer | ←/→ to navigate fi\n"
        "  f6 to decline | esc to cancel\n"),
    "short pane, field 1, 80 columns": (
        "  Other: None of the listed options: type your own answer.\n"
        "  If you picked a listed option, enter a note or type none to continue. If you\n"
        "  picked Other, enter your own answer.\n"
        "\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to submit answer | ←/→ to navigate fields | f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, field 1, 120 columns": (
        "  Green:\n"
        "  Other: None of the listed options: type your own answer.\n"
        "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter your own answer.\n"
        "\n"
        "  oth\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to submit answer | ←/→ to navigate fields | f6 to decline | esc to cancel\n"),
    "short pane, error, 70 columns": (
        "  Blue:\n"
        "  Green:\n"
        "  Other: None of the listed options: type your own answer.\n"
        "  If you picked a listed option, enter a note or type none to\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer required fields before submitting. | enter to\n"
        "  ←/→ to navigate fields | f6 to decline | esc to cancel\n"),
    "short pane, error, 76 columns": (
        "  Blue:\n"
        "  Green:\n"
        "  Other: None of the listed options: type your own answer.\n"
        "  If you picked a listed option, enter a note or type none to continue. If\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer required fields before submitting. | enter to submit\n"
        "  ←/→ to navigate fields | f6 to decline | esc to cancel\n"),
    "short pane, error, 100 columns": (
        "  Blue:\n"
        "  Green:\n"
        "  Other: None of the listed options: type your own answer.\n"
        "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer required fields before submitting. | enter to submit answer | ←/→ to navigat\n"
        "  f6 to decline | esc to cancel\n"),
    "short pane, field 1, 26 columns": (
        "  a note or type none\n"
        "  to continue. If you\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, field 1, 30 columns": (
        "  you picked Other, enter\n"
        "  your own answer.\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to subm\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, field 1, 31 columns": (
        "  you picked Other, enter\n"
        "  your own answer.\n"
        "  › 1. Blue\n"
        "  option 1/3 | enter to submi\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, error, 26 columns": (
        "  a note or type none\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer re\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, error, 30 columns": (
        "  you picked Other, enter\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer requir\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "short pane, error, 31 columns": (
        "  you picked Other, enter\n"
        "  › 1. Blue\n"
        "  option 1/3 | Answer require\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "option 1/12, 26 columns": (
        "  your own answer.\n"
        "\n"
        "  › 1. Opt 1\n"
        "  option 1/12 | enter to\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "option 12/12, 26 columns": (
        "  your own answer.\n"
        "\n"
        "  › 12. Other\n"
        "  option 12/12 | enter t\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "option 12/12 with the error, 26 columns": (
        "  your own answer.\n"
        "  › 12. Other\n"
        "  option 12/12 | Answer\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "option 100/100, 26 columns": (
        "  Opt 20:\n"
        "  Opt 21:\n"
        "  › 100. Other\n"
        "  option 100/100 | enter\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "option 100/100 with the error, 26 columns": (
        "  Opt 20:\n"
        "  › 100. Other\n"
        "  option 100/100 | Answe\n"
        "  enter to submit answer\n"
        "  ←/→ to navigate fields\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, option 100/100, 26 columns": (
        "  Opt 20:\n"
        "  Opt 21:\n"
        "  Opt 22:\n"
        "  › 100. Opt 100\n"
        "  option 100/100 | enter\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, option 12/12, 24 columns": (
        "    9. Opt 9\n"
        "    10. Opt 10\n"
        "    11. Opt 11\n"
        "  › 12. Opt 12\n"
        "  option 12/12 | enter\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, option 100/100, 35 columns": (
        "  Opt 21:\n"
        "  Opt 22:\n"
        "  Opt 23:\n"
        "  Opt 24:\n"
        "  › 100. Opt 100\n"
        "  option 100/100 | enter to submi\n"
        "  esc to cancel\n"),
    "one field, 46 columns": (
        "  › 1. Alpha\n"
        "    2. Beta\n"
        "    3. Gamma\n"
        "    4. Delta\n"
        "    5. Epsilon\n"
        "  enter to submit | f6 to decline\n"
        "  esc to cancel\n"),
    "one text field, 46 columns": (
        "  t\n"
        "  Name it\n"
        "  ──────────────────────────────────────────\n"
        "  › Type your answer\n"
        "  ──────────────────────────────────────────\n"
        "  enter to submit | f6 to decline\n"
        "  esc to cancel\n"),
    "one text field, 30 columns": (
        "  Name it\n"
        "  ──────────────────────────\n"
        "  › Type your answer\n"
        "  ──────────────────────────\n"
        "  enter to submit\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, short pane, 56 columns": (
        "  Epsilon: Fifth\n"
        "\n"
        "  c\n"
        "  Pick one\n"
        "  › 1. Alpha\n"
        "    2. Beta\n"
        "  option 1/5 | enter to submit | f6 to decline | esc t\n"),
    "one field, short pane, 60 columns": (
        "  Epsilon: Fifth\n"
        "\n"
        "  c\n"
        "  Pick one\n"
        "  › 1. Alpha\n"
        "    2. Beta\n"
        "  option 1/5 | enter to submit | f6 to decline | esc to ca\n"),
    "one field, short pane, 120 columns": (
        "  Epsilon: Fifth\n"
        "\n"
        "  c\n"
        "  Pick one\n"
        "  › 1. Alpha\n"
        "    2. Beta\n"
        "  option 1/5 | enter to submit | f6 to decline | esc to cancel\n"),
    "one field, short pane, 30 columns": (
        "  Opt 3:\n"
        "  Opt 4:\n"
        "  Opt 5:\n"
        "  › 1. Opt 1\n"
        "  option 1/5 | enter to subm\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, option 12/12, 26 columns": (
        "    9. Opt 9\n"
        "    10. Opt 10\n"
        "    11. Opt 11\n"
        "  › 12. Opt 12\n"
        "  option 12/12 | enter t\n"
        "  f6 to decline\n"
        "  esc to cancel\n"),
    "one field, wrapped last label": (
        "\n"
        "  c\n"
        "  Pick one\n"
        "  › 1. Start implementation\n"
        "    2. Approve the plan and stop here so that it can be\n"
        "       picked up later in a fresh context\n"
        "  enter to submit | f6 to decline | esc to cancel\n"),
    "one field, wrapped last label of 12": (
        "    10. Opt 10 with a long label that needs more than one\n"
        "        row in this pane\n"
        "    11. Opt 11 with a long label that needs more than one\n"
        "        row in this pane\n"
        "    12. Opt 12 with a long label that needs more than one\n"
        "        row in this pane\n"
        "  enter to submit | f6 to decline | esc to cancel\n"),
}

# A choice with Other, whole: the option list, then the note or typed answer.
FIELD_1_FORM = (
    "  Field 1/2 (2 required unanswered)\n"
    "  Server: aitask_questions\n"
    "\n"
    "  Pick or type\n"
    "  Blue:\n"
    "  Green:\n"
    "  Other: None of the listed options: type your own answer.\n"
    "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter your own answer.\n"
    "\n"
    "  oth\n"
    "  Pick or type\n"
    "  › 1. Blue\n"
    "    2. Green\n"
    "    3. Other\n"
    "  enter to submit answer | ←/→ to navigate fields | f6 to decline | esc to cancel\n")
FIELD_2_FORM = (
    "  Field 2/2 (1 required unanswered)\n"
    "  Server: aitask_questions\n"
    "\n"
    "  Pick or type\n"
    "  Blue:\n"
    "  Green:\n"
    "  Other: None of the listed options: type your own answer.\n"
    "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter your own answer.\n"
    "\n"
    "  Notes or your own answer\n"
    "  If you picked a listed option, enter a note or type none to continue. If you picked Other, enter your own answer.\n"
    "  ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
    "  › Type your answer\n"
    "  ────────────────────────────────────────────────────────────────────────────────────────────────────────────────────\n"
    "  enter to submit all | ^p / ^n change field | f6 to decline | esc to cancel\n")

# The same pane after the answer: the composer and its status rows are back.
CLOSED_FORM = (
    "\n"
    "────────────────────────────────────────────────────────────\n"
    "› Ask Codex to do anything\n"
    "────────────────────────────────────────────────────────────\n"
    "  fake default · ~/proj\n"
    "  ← for agents · ? for shortcuts   ⚠ 1 warning · f2 to view\n")
