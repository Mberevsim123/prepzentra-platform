"""Task instructions for each step. The agent's own prompt (agents/catalog.py) comes first, then these."""

JSON_ONLY = "Reply with one JSON object and nothing else."

RESEARCH = f"""
Read the syllabus in <syllabus> and list the topics it examines, in its own order.
{JSON_ONLY} Shape: {{"topics": [{{"name": str, "outline": str, "quote": str, "subtopics": [str]}}]}}
- name: the topic as the syllabus names it, without numbering.
- outline: in your own words, up to 80 words, what a candidate must know or be able to do. Do not copy sentences.
- quote: a short line (3 to 12 words) copied exactly from the syllabus that shows the topic is there.
- subtopics: up to 12 names that use the syllabus's own words.
List only what the syllabus contains. Leave out aims, instructions and reading lists. At most 40 topics.
""".strip()

GENERATE = f"""
Write original multiple-choice questions for the topic in <task>.
{JSON_ONLY} Shape: {{"questions": [{{"passage": str or null, "stem": str, "correct_answer": str,
"wrong_answers": [str, str, str], "explanation": str, "difficulty": "EASY" | "MEDIUM" | "HARD",
"subtopic": str or null}}]}}
- Stay within the topic outline and at the standard of the examination.
- Work out each answer fully before you write it. Exactly one option is correct; the wrong ones are believable
  mistakes, similar in length and style, and clearly wrong.
- The explanation teaches: show the working or the rule step by step, so a candidate could do a similar question.
  Do not say how a wrong option might have been reached. Refer to options by what they say, never by letter, because
  the options are shuffled. Write plain sentences, not bullet points.
- Every condition must hold. The answer belongs to the set the question names: no fractions for an operation on the
  integers. Units and constants such as π are kept, and a cubic has a local maximum, not a maximum value.
- Write new questions. Never copy or lightly reword a real examination question or textbook, and never mention an
  examination body, a year or a past question.
- Everything must work as plain text: no pictures, tables, underlining, links, Markdown or LaTeX. Write maths with
  ordinary and Unicode characters, such as x², √3, ½, ≤ and H₂O.
- Do not use "all of the above" or "none of the above". Avoid facts that change over time.
- subtopic: one of the listed names, or null. Mix the difficulties: about 30% easy, 50% medium, 20% hard.
- <existing> lists questions we already have. Do not repeat them.
""".strip()

ANSWER = f"""
Answer each question in <questions> yourself. Work it out from first principles before choosing.
{JSON_ONLY} Shape: {{"answers": [{{"id": str, "choice": "A" | "B" | "C" | "D" | null, "one_correct": bool,
"sure": bool}}]}}
- choice: the correct option, or null if none is correct.
- one_correct: true only if exactly one option is correct and the question has a single clear reading. Say false if
  the answer breaks a condition in the question, such as a fraction where it speaks of integers.
- sure: true only if you are certain. If you are working from a vague memory of a fact, say false.
Return one entry for every id.
""".strip()

REVIEW = f"""
Review each question in <questions> against the topic and examination in <task>. Look for reasons to refuse it.
{JSON_ONLY} Shape: {{"reviews": [{{"id": str, "answer_correct": bool, "explanation_correct": bool, "on_topic": bool,
"clear": bool, "exam_standard": bool, "repeated": bool, "note": str}}]}}
- answer_correct: the marked answer is right, meets every condition in the question (set, domain, units, constants),
  and every other option is wrong.
- explanation_correct: every step and statement in it is true, including anything said about wrong
  options, and it leads to the marked answer.
- on_topic: it tests something in the topic outline.
- clear: grammatical British English, complete, with one reading.
- exam_standard: it suits a senior secondary candidate sitting this examination.
- repeated: it tests the same thing in the same way as a question in <existing> or an earlier one in the list.
- note: one short sentence, needed when anything is wrong.
Return one entry for every id. When in doubt, refuse.
""".strip()
