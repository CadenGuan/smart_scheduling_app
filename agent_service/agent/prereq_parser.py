import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

from .prereq_models import Prerequisite

DEFAULT_OUTPUT_JSON = os.path.join(Path(__file__).resolve().parents[1], "data", "course_dag.json")

COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b")
_KEEP_OR_TOKEN = "\x00KEEP_OR\x00"
_KEEP_OR_RE = re.compile(r"\bor\s+(higher|better|more|greater|above|equivalent|comparable)\b", re.I)

_NOISE_OTHER_SET = {
    "higher",
    "better",
    "more",
    "greater",
    "above",
    "equivalent",
    "comparable",
    "consent",
    "permission",
}


def _strip_boilerplate(raw_text: str) -> str:
    clean = re.sub(r"\s+", " ", raw_text.replace("\xa0", " ")).strip()
    clean = re.sub(r"\bPrerequisite(?:\(s\)|s)?\s*:\s*", "", clean, flags=re.I)

    # Antirequisites and enrollment restrictions / catalog advisories
    patterns = [
        r"Antirequisite[s]?:.*$",
        r"Students\s+who\s+have\s+already\s+taken\b.*?(?:\.|$)",
        r"Students\s+(?:cannot|may\s+not)\s+(?:enroll|receive\s+credit)\b.*?(?:\.|$)",
        r"Credit\s+not\s+given\b.*?(?:\.|$)",
        r"Enrollment\s+(?:is\s+)?restricted\s+to\b.*?(?:\.|$)",
        r"Enrollment\s+is\s+by\s+permission\s+of\b[^.]*?restricted\s+to\b.*?(?:\.|$)",
        r"\b(?:previous\s+or\s+concurrent|concurrent\s+or\s+previous|prior\s+or\s+concurrent)\s+enrollment\s+(?:in\s+)?",
        r"\bis\s+required\b\.?",
        r"Prerequisite\s+courses?\s+waived\b.*?(?:\.|$)",
        r"Undergraduates\s+may\s+enroll\b.*?(?:\.|$)",
        r"Recommended\s+for\b.*?(?:\.|$)",
        r"It\s+is\s+recommended\s+but\s+not\s+required\b.*?(?:\.|$)",
        r"See\s+the\s+UCSC\s+Exam\s+Equivalency\s+Chart\b.*?(?:\.|$)",
        r"\b[A-Z]{2,5}\s*\d+[A-Z]*\s+recommended\b\.?",
        r"\bBasic\s+knowledge\s+of\b.*?\bis\s+assumed\b\.?",
    ]
    for pat in patterns:
        clean = re.sub(pat, " ", clean, flags=re.I)

    clean = re.sub(r"\s+", " ", clean).strip(" .;,-")
    return clean


def _parse_atomic_items(clause_text: str, last_dept: str = "") -> tuple[List[Dict[str, Any]], str]:
    """Parses a single atomic option/requirement text into COURSE or OTHER nodes."""
    text = clause_text.replace(_KEEP_OR_TOKEN, "or").strip(" .;,-")
    if not text:
        return [], last_dept

    matches = COURSE_CODE_RE.findall(text)
    if matches:
        seen: set[str] = set()
        nodes: List[Dict[str, Any]] = []
        cur_dept = last_dept
        for dept, num in matches:
            cur_dept = dept
            code = f"{dept} {num}"
            if code not in seen:
                seen.add(code)
                nodes.append({"type": "COURSE", "course": code})
        return nodes, cur_dept

    shorthand_match = re.fullmatch(r"(\d+[A-Z]*)", text)
    if shorthand_match and last_dept:
        return [{"type": "COURSE", "course": f"{last_dept} {shorthand_match.group(1)}"}], last_dept

    if text.lower() in _NOISE_OTHER_SET or text.lower() in ("none", "n/a", "no prerequisite"):
        return [], last_dept
    return [{"type": "OTHER", "description": text}], last_dept


def _parse_or_segment(segment: str) -> Any:
    """Parses a segment that may contain OR branches (and 'X or higher' comparators)."""
    has_courses = bool(COURSE_CODE_RE.search(segment))
    masked = _KEEP_OR_RE.sub(lambda m: f"{_KEEP_OR_TOKEN} {m.group(1)}", segment)
    if has_courses or re.search(
        r"\b(?:score|exam|permission|consent|proficiency|standing)\b", segment, re.I
    ):
        tokens = re.split(
            r"(?:,\s*|\s+)or\s+|\s*,\s*(?=[A-Z]{2,5}\s*\d|a\s+score\b|score\s+of\b)",
            masked,
            flags=re.I,
        )
    else:
        tokens = [masked]

    options: List[Dict[str, Any]] = []
    last_dept = ""
    for tok in tokens:
        items, last_dept = _parse_atomic_items(tok, last_dept=last_dept)
        options.extend(items)

    if not options:
        return None
    if len(options) == 1:
        return options[0]
    return {"type": "OR", "options": options}


def _parse_and_part(part_text: str) -> List[Any]:
    """Splits comma-and ('..., and ...') or bare course-level 'A and B' before OR splitting."""
    if COURSE_CODE_RE.search(part_text):
        sub_parts = re.split(r",\s*and\s+|\s+and\s+(?=[A-Z]{2,5}\s*\d)", part_text, flags=re.I)
    else:
        sub_parts = [part_text]
    nodes: List[Any] = []
    for sp in sub_parts:
        sp_clean = sp.strip(" .;,-")
        if not sp_clean:
            continue
        parsed = _parse_or_segment(sp_clean)
        if parsed is not None:
            nodes.append(parsed)
    return nodes


def parse_prerequisite_text_rules(raw_text: str) -> Dict[str, Any]:
    """
    Deterministic rule-based parser for prerequisite text.
    Identifies COURSE nodes strictly via regex and emits OTHER nodes for genuine
    non-course prerequisite fulfillers inside AND and OR groups.
    """
    if not raw_text or raw_text.strip().lower() in ("none", "n/a", "no prerequisite", "none."):
        return {"root_group": {"type": "AND", "courses": []}}

    clean = raw_text.replace("\xa0", " ").strip()
    clean = re.sub(r"Antirequisite[s]?:.*$", "", clean, flags=re.I | re.S)
    clean = re.sub(
        r"Students\s+(?:cannot|may not)\s+(?:enroll|receive credit).*$",
        "",
        clean,
        flags=re.I | re.S,
    )
    clean = re.sub(r"Credit\s+not\s+given.*$", "", clean, flags=re.I | re.S).strip()

    # Split major semicolon-separated clauses and keep explicit leading connectors
    raw_parts = [p.strip() for p in clean.split(";") if p.strip()]
    parsed_clauses: List[tuple[str, List[Any]]] = []
    for idx, part in enumerate(raw_parts):
        conn = "AND"
        body = part
        if idx > 0 and re.match(r"^or\b", part, flags=re.I):
            conn = "OR"
            body = re.sub(r"^or\s+", "", part, flags=re.I).strip()
        elif re.match(r"^and\b", part, flags=re.I):
            body = re.sub(r"^and\s+", "", part, flags=re.I).strip()
        nodes = _parse_and_part(body)
        if nodes:
            parsed_clauses.append((conn, nodes))

    if not parsed_clauses:
        return {"root_group": {"type": "AND", "courses": []}}

    # If all subsequent semicolon clauses are '; or', build a single flat OR group
    if len(parsed_clauses) > 1 and all(conn == "OR" for conn, _ in parsed_clauses[1:]):
        or_opts: List[Any] = []
        for _, nodes in parsed_clauses:
            for n in nodes:
                if isinstance(n, dict) and n.get("type") == "OR":
                    or_opts.extend(n.get("options", []))
                else:
                    or_opts.append(n)
        return {"root_group": {"type": "OR", "options": or_opts}}

    # Combine mixed clauses left-to-right (AND items; trailing '; or' merges as OR option)
    and_items: List[Any] = []
    for conn, nodes in parsed_clauses:
        if conn == "OR" and and_items:
            rhs = nodes[0] if len(nodes) == 1 else {"type": "AND", "courses": nodes}
            prev = and_items[-1]
            if isinstance(prev, dict) and prev.get("type") == "OR":
                prev["options"].append(rhs)
            else:
                and_items[-1] = {"type": "OR", "options": [prev, rhs]}
        else:
            and_items.extend(nodes)

    if len(and_items) == 1 and isinstance(and_items[0], dict) and and_items[0].get("type") == "OR":
        return {"root_group": and_items[0]}

    return {"root_group": {"type": "AND", "courses": and_items}}


def parse_prerequisite_text_llm(raw_text: str) -> Dict[str, Any]:
    """
    Parses prerequisite text into nested logic tree using Gemini structured output.
    Falls back to deterministic rule-based parser if API key is not present.
    """
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    use_mock = os.environ.get("USE_MOCK_AGENT", "false").lower() in ("true", "1", "t")
    if not api_key or use_mock or "PYTEST_CURRENT_TEST" in os.environ:
        return parse_prerequisite_text_rules(raw_text)

    try:
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_google_genai import ChatGoogleGenerativeAI

        model_name = os.environ.get("GEMINI_MODEL", "gemini-1.5-flash")
        llm = ChatGoogleGenerativeAI(model=model_name, google_api_key=api_key, temperature=0)
        structured_llm = llm.with_structured_output(Prerequisite)

        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """You are a strict JSON parser for university prerequisites.
Convert the text into a nested logic tree matching the Prerequisite schema.
RULES:
1. Semicolons separate major clauses: 'A; and B or C' -> A AND (B OR C); 'A; or B; or C' -> A OR B OR C.
2. 'A or B' -> OR group with options; 'A and B' -> AND group with courses.
3. Official course codes (e.g. 'CSE 101', 'CHEM 4BL') MUST use type 'COURSE'.
4. Non-course prerequisite fulfillers (e.g. MPE score, AP exam, instructor consent, Entry Level Writing) MUST use type 'OTHER' with 'description'.
5. Exclude antirequisites and 'Enrollment restricted to...' boilerplate.
Return ONLY valid structured output.""",
                ),
                ("human", "Parse this prerequisite text: {text}"),
            ]
        )

        chain = prompt | structured_llm
        result = chain.invoke({"text": raw_text})
        return result.model_dump() if hasattr(result, "model_dump") else dict(result)
    except Exception:
        return parse_prerequisite_text_rules(raw_text)


def parse_prerequisites_from_db(
    db_path: str,
    output_json_path: str = DEFAULT_OUTPUT_JSON,
    use_offline_parser: bool = True,
) -> Dict[str, Any]:
    """
    Extracts distinct lecture course prerequisites from SQLite academic_catalog.db
    and saves the nested logic DAG to course_dag.json.
    """
    if not os.path.exists(db_path):
        return {}

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT course_code, raw_prereqs
        FROM courses
        WHERE course_code IS NOT NULL AND section_type = 'LECTURE'
        ORDER BY (raw_prereqs IS NOT NULL AND TRIM(raw_prereqs) != '') DESC, id ASC
        """
    )
    rows = cursor.fetchall()
    conn.close()

    dag: Dict[str, Any] = {}
    parser_fn = parse_prerequisite_text_rules if use_offline_parser else parse_prerequisite_text_llm

    for code, raw_text in rows:
        c_code = code.strip().upper()
        if c_code in dag:
            continue

        dag[c_code] = parser_fn(raw_text or "")

    os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(dag, f, indent=2)

    return dag
