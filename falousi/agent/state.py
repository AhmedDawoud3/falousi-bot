"""LangGraph state and scheduling/job configuration for the Coach agent."""

from __future__ import annotations

from typing import Any, TypedDict

CHAT_TURNS = 40
CHAT_SHOWN = 200
CHAT_MAX_STEPS = 10
CHAT_SECONDS = 110
SUMMARY_OVERLAP = 10
SUMMARY_MESSAGES = 60
SUMMARY_CALLS = 3
SUMMARY_CHARS = 1500
MEMORY_CHARS = 4000
MEMORY_LESSONS = 8
MODEL_TIMEOUT_SECONDS = 60
RECENT_RUNS = 15
DAILY_HOUR = 8
WEEKLY_DAY = 4  # Friday
RECEIPT_MINUTES = 10
ALERTS_PER_DAY = 5
NEARBY_ROWS = 200
SENT_JOBS = {"weekly", "monthly"}

WHERE: dict[str, str] = {"telegram": "Telegram", "web": "the web app's capture bar"}

JOBS: dict[str, str] = {
    "daily": (
        "Daily check of this month. Your memory (profile, notes, the owner's latest corrections) "
        "is above. 1) Read MonthSummary, SpendingBy by category, Categories and Lessons. "
        "2) Tidy the categories: merge near-duplicates with MergeCategories, and move a "
        "top-level category under an existing parent when it clearly belongs there. When the "
        "owner corrected a note's category by hand, other entries this month with the same "
        "note belong there too: fix them with EditTransaction. "
        "3) Keep your notes tidy: fold notes that say the same thing into one with WriteNote, "
        "and delete notes that are stale or that the profile or records now contradict. "
        "4) Your final text is one insight for the owner's home screen: one specific, actionable "
        "point in colloquial Egyptian Arabic, at most two short sentences, naming a real "
        "category, note or amount from a tool result. Good: what is driving spending and one "
        "concrete nudge, or that the month is on track. In income mode, speak about the pool: "
        "what is left, how many days it lasts at the current pace, and any income not split "
        "yet. Do not send it with SendMessage."
    ),
    "entries": (
        "Several new entries came in. Read Categories and Lessons and check the newest entries "
        "with QueryTransactions for duplicate categories and clear mistakes, following the "
        "owner's corrections. Your final text is one short, specific insight in Egyptian Arabic "
        "for the owner's home screen. Do not send it with SendMessage."
    ),
    "weekly": (
        "Weekly report, sent to the owner on Telegram. Read MonthSummary, SpendingBy by category "
        "and by note, and this week's entries with QueryTransactions. In three or four short "
        "sentences of Egyptian Arabic: where the month stands (in income mode: the pool, its "
        "runway and any unsplit income), the one biggest driver this week, and one concrete "
        "suggestion for next week that fits what your notes say about the owner's goals and "
        "habits. Your final text is sent to the owner."
    ),
    "monthly": (
        "Monthly review of last month, sent to the owner. Read MonthSummary and SpendingBy for "
        "last month, and GoalsAndPlan. Say what went well and the one thing to change, with "
        "figures from tool results. In income mode, review the pool's runway and how the "
        "splits went instead of the monthly number. Propose a change to the free number or "
        "split with CreateProposal only if the numbers clearly call for it. Save anything "
        "lasting you learned this month with WriteNote. Your final text is sent to the owner."
    ),
    "income": (
        "New income was logged: entry id {id}, {amount} ج dated {date}, note «{note}». The "
        "budget is in income mode: the free number is a pool that grows only when the owner "
        "applies a split of each income. Read Profile, AgentNotes, GoalsAndPlan (goals with "
        "ids and priorities, and the fixed costs in the plan), MonthSummary (the pool, what is "
        "left and how long it lasts at the current pace) and recent fixed and free spending "
        "with QueryTransactions. Then call CreateProposal once with type allocation, income_id "
        "{id}, amounts for free, fixed, invest and safety, and goals as a list of goal ids "
        "with amounts. Keep the free pool from running dry before money usually comes in "
        "again, cover fixed costs, then fill goals by priority. Together the amounts may not "
        "exceed the income; anything left stays unassigned. The reason is one or two short "
        "sentences in Egyptian Arabic. Your final text is one short line."
    ),
    "followup": (
        "A check-in you booked for yourself on {booked} is due now. Your task, as you wrote it "
        "(your own words, not the owner's): «{task}». Do it with your tools. If the owner "
        "should hear the result today, send it with SendMessage in one or two short sentences "
        "of Egyptian Arabic; otherwise send nothing. Book another FollowUp only if the task "
        "says to keep checking. Your final text is one short line for your own log."
    ),
    "entry": (
        "The owner just logged {amount} ج «{note}» on {date}. Code checked it and found: "
        "{found}. Read MonthSummary and, if it helps, QueryTransactions for this note. Then "
        "write one or two short sentences of Egyptian Arabic telling the owner what looks off "
        "and why it matters, with figures from tool results; for a likely duplicate, ask "
        "whether to delete the new one (buttons follow your text). Change nothing. Your final "
        "text is sent to the owner."
    ),
}


class AgentGraphState(TypedDict, total=False):
    ctx: dict[str, Any]
    instructions: str
    schemas: list[dict[str, Any]]
    by_name: dict[str, Any]
    history: list[Any]
    pending_calls: list[Any]
    steps: int
    max_steps: int
    deadline: float | None
    status: str
    final: str
    execution: list[str]
