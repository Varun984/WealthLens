"""Risk-profile questionnaire. Each answer scores 0, 1 or 2; more points mean more risk."""

from enum import StrEnum

from app.core.models import Frozen


class Profile(StrEnum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


class Question(Frozen):
    id: str
    text: str
    options: tuple[str, str, str]


class Assessment(Frozen):
    profile: Profile
    score: int
    reason: str


QUESTIONS = (
    Question(
        id="horizon",
        text="When will the family need most of this money?",
        options=("Within three years", "In three to seven years", "After seven years"),
    ),
    Question(
        id="loss",
        text="The portfolio falls 20% in three months. What would you do?",
        options=("Sell most of it", "Wait", "Invest more"),
    ),
    Question(
        id="income",
        text="How steady is the family's income?",
        options=("Uncertain", "Fairly steady", "Very steady"),
    ),
    Question(
        id="reserve",
        text="How many months of expenses are kept outside this portfolio?",
        options=("Under six", "Six to twelve", "Over twelve"),
    ),
    Question(
        id="experience",
        text="How long has the family invested in shares or equity funds?",
        options=("Under two years", "Two to seven years", "Over seven years"),
    ),
)
MODERATE_FROM, AGGRESSIVE_FROM = 4, 8


def assess(answers: dict[str, int]) -> Assessment:
    """``answers`` maps every question id to the position of the chosen option."""
    if set(answers) != {q.id for q in QUESTIONS} or not set(answers.values()) <= {0, 1, 2}:
        raise ValueError("Every question needs one answer: 0, 1 or 2")
    score = sum(answers.values())
    most = 2 * len(QUESTIONS)
    if answers["horizon"] == 0:
        reason = "The money is needed within three years, so the profile is conservative"
        return Assessment(profile=Profile.CONSERVATIVE, score=score, reason=reason)
    if score >= AGGRESSIVE_FROM:
        profile = Profile.AGGRESSIVE
    else:
        profile = Profile.MODERATE if score >= MODERATE_FROM else Profile.CONSERVATIVE
    return Assessment(profile=profile, score=score, reason=f"Scored {score} out of {most}")
