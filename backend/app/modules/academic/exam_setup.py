"""JAMB, WAEC and NECO with their subject lists. Run by `python -m app.cli seed`.

Rows are only ever added. A name edited or a subject archived by staff is left alone.

Sources, read on 2026-12-30:
- JAMB: the E-syllabus list on https://ibass.jamb.gov.ng (25 subjects).
- WAEC: "What are the entry regulations for WASSCE?", https://waecnigeria.org/node/102. Citizenship and Heritage
  Studies and Digital Technologies are left out: WAEC says they are not examined until 2028.
- NECO: the 2027 SSCE Internal timetable as reproduced at https://myschoolgist.com/news/neco-ssce-timetable/.
  NECO's own copy could not be opened, so this list still needs checking against it.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.engine import Connection

SUBJECTS: dict[str, str] = {
    "ACCOUNTING": "Accounting",
    "AGRICULTURE": "Agricultural Science",
    "ARABIC": "Arabic",
    "BEAUTY-COSMETOLOGY": "Beauty and Cosmetology",
    "BIOLOGY": "Biology",
    "CATERING-CRAFT": "Catering Craft",
    "CHEMISTRY": "Chemistry",
    "CIVIC-EDUCATION": "Civic Education",
    "COMMERCE": "Commerce",
    "COMPUTER-HARDWARE-GSM": "Computer Hardware and GSM Repairs",
    "COMPUTER-STUDIES": "Computer Studies",
    "CRS": "Christian Religious Studies",
    "ECONOMICS": "Economics",
    "ENGLISH": "English Language",
    "FASHION-DESIGN": "Fashion Design and Garment Making",
    "FOODS-NUTRITION": "Foods and Nutrition",
    "FRENCH": "French",
    "FURTHER-MATHEMATICS": "Further Mathematics",
    "GEOGRAPHY": "Geography",
    "GOVERNMENT": "Government",
    "HAUSA": "Hausa",
    "HEALTH-EDUCATION": "Health Education",
    "HISTORY": "Nigerian History",
    "HOME-ECONOMICS": "Home Economics",
    "HOME-MANAGEMENT": "Home Management",
    "HORTICULTURE": "Horticulture and Crop Production",
    "IGBO": "Igbo",
    "ISLAMIC-STUDIES": "Islamic Studies",
    "LITERATURE": "Literature in English",
    "LIVESTOCK-FARMING": "Livestock Farming",
    "MARKETING": "Marketing",
    "MATHEMATICS": "General Mathematics",
    "MUSIC": "Music",
    "PHYSICAL-EDUCATION": "Physical Education",
    "PHYSICAL-HEALTH-EDUCATION": "Physical and Health Education",
    "PHYSICS": "Physics",
    "SOLAR-PV": "Solar Photovoltaic Installation and Maintenance",
    "TECHNICAL-DRAWING": "Technical Drawing",
    "VISUAL-ART": "Visual Art",
    "YORUBA": "Yoruba",
}

_WAEC_AND_NECO = (
    "ACCOUNTING AGRICULTURE ARABIC BEAUTY-COSMETOLOGY BIOLOGY CATERING-CRAFT CHEMISTRY COMMERCE COMPUTER-HARDWARE-GSM "
    "CRS ECONOMICS ENGLISH FASHION-DESIGN FOODS-NUTRITION FRENCH FURTHER-MATHEMATICS GEOGRAPHY GOVERNMENT HAUSA "
    "HEALTH-EDUCATION HISTORY HOME-MANAGEMENT IGBO ISLAMIC-STUDIES LITERATURE LIVESTOCK-FARMING MARKETING MATHEMATICS "
    "MUSIC PHYSICAL-EDUCATION PHYSICS TECHNICAL-DRAWING VISUAL-ART YORUBA"
).split()

# (body code, body name, exam code, exam name, subject codes, names this exam uses in place of the shared one)
EXAMS: list[tuple[str, str, str, str, list[str], dict[str, str]]] = [
    (
        "JAMB",
        "Joint Admissions and Matriculation Board",
        "UTME",
        "Unified Tertiary Matriculation Examination",
        (
            "ACCOUNTING AGRICULTURE ARABIC BIOLOGY CHEMISTRY COMMERCE COMPUTER-STUDIES CRS ECONOMICS ENGLISH FRENCH "
            "GEOGRAPHY GOVERNMENT HAUSA HISTORY HOME-ECONOMICS IGBO ISLAMIC-STUDIES LITERATURE MATHEMATICS MUSIC "
            "PHYSICAL-HEALTH-EDUCATION PHYSICS VISUAL-ART YORUBA"
        ).split(),
        {
            "ACCOUNTING": "Principles of Accounts",
            "ENGLISH": "Use of English",
            "HISTORY": "History",
            "MATHEMATICS": "Mathematics",
            "VISUAL-ART": "Art",
        },
    ),
    (
        "WAEC",
        "West African Examinations Council",
        "WASSCE",
        "West African Senior School Certificate Examination",
        [*_WAEC_AND_NECO, "HORTICULTURE", "SOLAR-PV"],
        {"AGRICULTURE": "Agriculture"},
    ),
    (
        "NECO",
        "National Examinations Council",
        "SSCE",
        "Senior School Certificate Examination",
        [*_WAEC_AND_NECO, "CIVIC-EDUCATION", "COMPUTER-STUDIES"],
        {},
    ),
]


def seed_examinations(conn: Connection) -> None:
    def add(table: str, columns: dict[str, object]) -> None:
        names = ["id", "status", "created_at", "updated_at", *columns]
        values = [":id", "'ACTIVE'", "now()", "now()", *(f":{c}" for c in columns)]
        conn.execute(
            text(
                f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join(values)}) ON CONFLICT DO NOTHING"  # noqa: S608  # nosec B608 - fixed table and column names
            ),
            {"id": uuid.uuid4(), **columns},
        )

    add("academic_countries", {"code": "NG", "name": "Nigeria"})
    for code, name in SUBJECTS.items():
        add("academic_subjects", {"code": code, "name": name})
    for body, body_name, exam, exam_name, codes, names in EXAMS:
        add("academic_examination_bodies", {"code": body, "name": body_name})
        conn.execute(
            text(
                "INSERT INTO academic_body_countries (body_id, country_id, status, created_at, updated_at) "
                "SELECT b.id, c.id, 'ACTIVE', now(), now() FROM academic_examination_bodies b, academic_countries c "
                "WHERE b.code = :body AND c.code = 'NG' ON CONFLICT DO NOTHING"
            ),
            {"body": body},
        )
        body_id = conn.execute(
            text("SELECT id FROM academic_examination_bodies WHERE code = :c"), {"c": body}
        ).scalar_one()
        add("academic_examinations", {"body_id": body_id, "code": exam, "name": exam_name})
        for code in codes:
            conn.execute(
                text(
                    "INSERT INTO academic_examination_subjects "
                    "(examination_id, subject_id, display_name, status, created_at, updated_at) "
                    "SELECT e.id, s.id, :label, 'ACTIVE', now(), now() "
                    "FROM academic_examinations e, academic_subjects s "
                    "WHERE e.body_id = :body_id AND e.code = :exam AND s.code = :subject ON CONFLICT DO NOTHING"
                ),
                {"label": names.get(code), "body_id": body_id, "exam": exam, "subject": code},
            )
        _seed_practice_settings(conn, body, exam)


def _seed_practice_settings(conn: Connection, body: str, exam: str) -> None:
    """Questions per practice session. JAMB sets 60 in Use of English and 40 elsewhere. The WAEC and NECO numbers are
    our starting values, not official ones. Mocks follow
    the UTME's pace for JAMB (180 questions in two hours, or 40 seconds each) and allow a minute elsewhere. Generation starts switched off, and staff changes are never overwritten."""
    conn.execute(
        text(
            "INSERT INTO exam_practice_settings "
            "(examination_id, subject_id, session_size, bank_target, mock_seconds_per_question, auto_generate, created_at, updated_at) "
            "SELECT es.examination_id, es.subject_id, n.size, n.size * 5, CASE WHEN b.code = 'JAMB' THEN 40 ELSE 60 END, false, now(), now() "
            "FROM academic_examination_subjects es "
            "JOIN academic_examinations e ON e.id = es.examination_id "
            "JOIN academic_examination_bodies b ON b.id = e.body_id "
            "JOIN academic_subjects s ON s.id = es.subject_id "
            "CROSS JOIN LATERAL (SELECT CASE WHEN s.code = :english THEN 60 WHEN b.code = 'JAMB' THEN 40 ELSE 50 END "
            "AS size) n WHERE b.code = :body AND e.code = :exam ON CONFLICT DO NOTHING"
        ),
        {"body": body, "exam": exam, "english": "ENGLISH"},
    )
