"""Fixed checks on AI output. No model is involved: the same input always gives the same decision."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, StrictBool, StringConstraints, ValidationError

from app.modules.agents.guard import detect_injection
from app.modules.question_bank.schemas import VersionIn

SIMILAR = 0.8  # share of words two questions may have in common before the second counts as a repeat

_BANNED = [
    # Never let an AI question look like a real past question.
    (re.compile(r"\b(JAMB|UTME|WAEC|WASSCE|NECO|SSCE|past questions?)\b", re.I), "names an exam or past question"),
    (re.compile(r"\b(diagram|figure|graph|table|image|picture|chart|map)\s+(above|below|shown|given)\b"
                r"|\bthe (diagram|image|picture)\b|\b(underlined|italici[sz]ed|bold(ed)?)\b", re.I),
     "needs a picture or formatting"),
    (re.compile(r"</?[a-z][^>]*>|\]\(|https?://|www\.|\\[a-zA-Z(\[]|\$\$|```", re.I), "contains markup or a link"),
]
_LETTER = re.compile(r"\b(options?|answers?|choices?)\s+(is\s+)?\(?[A-E]\b\)?", re.I)  # options are shuffled
_LUMP = re.compile(r"\b(all|none|both|neither|any)\s+of\s+(the\s+)?(above|these|options)\b|\bboth [A-D] and [A-D]\b", re.I)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DraftIn(BaseModel):
    """One question as the writer returns it. One right answer and three wrong ones, so there are always four
    options and exactly one marked correct; the server decides which letter each gets."""

    passage: str | None = None
    stem: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2_000)]
    correct_answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    wrong_answers: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]]
    explanation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=4_000)]
    difficulty: Literal["EASY", "MEDIUM", "HARD"]
    subtopic: str | None = None


class DraftsOut(BaseModel):
    questions: list[dict]


class AnswerIn(BaseModel):
    id: str
    choice: Literal["A", "B", "C", "D"] | None
    one_correct: StrictBool
    sure: StrictBool


class AnswersOut(BaseModel):
    answers: list[AnswerIn]


class ReviewIn(BaseModel):
    id: str
    answer_correct: StrictBool
    explanation_correct: StrictBool
    on_topic: StrictBool
    clear: StrictBool
    exam_standard: StrictBool
    repeated: StrictBool
    note: str = ""

    def quality_ok(self) -> bool:
        return self.on_topic and self.clear and self.exam_standard and not self.repeated


class ReviewsOut(BaseModel):
    reviews: list[ReviewIn]


class TopicIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    outline: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=800)]
    quote: Text
    subtopics: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]] = []


class TopicsOut(BaseModel):
    topics: list[TopicIn]


def parse[T: BaseModel](raw: str, model: type[T]) -> T | None:
    """The JSON object in a model's reply, or None if it is not exactly what was asked for."""
    try:
        return model.model_validate(json.loads(raw[raw.index("{") : raw.rindex("}") + 1]))
    except (ValueError, ValidationError):
        return None


def _words(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold())


def read_draft(item: dict) -> tuple[DraftIn | None, str | None]:
    """A usable question, or the reason it was refused."""
    try:
        draft = DraftIn.model_validate(item)
    except ValidationError:
        return None, "malformed"
    options = [draft.correct_answer, *draft.wrong_answers]
    if len(options) != 4 or len({" ".join(o.split()) for o in options}) != 4:
        return None, "needs four different options"
    draft.passage = (draft.passage or "").strip() or None
    draft.explanation = re.sub(r"^[ \t]*[•*-][ \t]+", "", draft.explanation, flags=re.M)
    if draft.passage and len(draft.passage) > 6_000:
        return None, "passage too long"
    everything = "\n".join([draft.passage or "", draft.stem, *options, draft.explanation])
    for pattern, reason in _BANNED:
        if pattern.search(everything):
            return None, reason
    if _LETTER.search(everything) or any(_LUMP.search(o) for o in options):
        return None, "refers to options by letter or position"
    if detect_injection(everything):
        return None, "looks like instructions to an AI"
    return draft, None


def to_version(draft: DraftIn, order: list[int]) -> VersionIn:
    """`order` places the options: order[0] is which of [correct, wrong, wrong, wrong] becomes option A."""
    options = [draft.correct_answer, *draft.wrong_answers]
    placed = [options[i] for i in order]
    return VersionIn(passage=draft.passage, stem=draft.stem, option_a=placed[0], option_b=placed[1],
                     option_c=placed[2], option_d=placed[3], correct_option="ABCD"[order.index(0)],  # type: ignore[arg-type]
                     explanation=draft.explanation, difficulty=draft.difficulty)


_NEGATIVE = {"not", "no", "except", "never", "false", "incorrect", "least", "without"}


def similar(one: str, two: str) -> bool:
    """Nearly the same wording. Different numbers or a "not" make a different question: 7 x 8 is not 9 x 6."""
    a, b = _words(one), _words(two)
    if sorted(w for w in a if any(c.isdigit() for c in w)) != sorted(w for w in b if any(c.isdigit() for c in w)):
        return False
    first, second = set(a), set(b)
    if first & _NEGATIVE != second & _NEGATIVE:
        return False
    return bool(first | second) and len(first & second) / len(first | second) >= SIMILAR


def _joined(value: str) -> str:
    return "".join(_words(value))


def grounded(topic: TopicIn, source: str) -> bool:
    """The quoted line must really be in the syllabus, and must be about the topic it is quoted for."""
    quote = _joined(topic.quote)
    if len(quote) < 6 or quote not in _joined(source):
        return False
    return supported(topic.name, topic.quote) or supported(topic.name, source)


def supported(name: str, source: str) -> bool:
    """Every main word of a name appears in the source."""
    main = [w for w in _words(name) if len(w) > 3] or _words(name)
    return bool(main) and set(main) <= set(_words(source))


def copied(outline: str, source: str, run: int = 12) -> bool:
    """Contains `run` or more consecutive words of the source: an outline must be in our own words."""
    words, text = _words(outline), " " + " ".join(_words(source)) + " "
    return any(" " + " ".join(words[i : i + run]) + " " in text for i in range(len(words) - run + 1))


def topic_code(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", "-", plain)[:40].strip("-")
