import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

DEFAULT_DEGREES_INDEX_URL = (
    "https://catalog.ucsc.edu/en/current/general-catalog/academic-programs/bachelors-degrees"
)
DEFAULT_DEGREE_GROUPS_PATH = os.path.join(
    Path(__file__).resolve().parents[1], "data", "degree_course_groups.json"
)
MAX_WORDS = 350
OVERLAP = 50

DEGREE_GROUP_SCORES: Dict[str, int] = {
    "LOWER_DIVISION": 1000,
    "UPPER_DIVISION": 800,
    "COMPREHENSIVE": 600,
    "DC": 500,
    "ELECTIVES": 400,
}

_COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b")
_ROMAN_NUMERALS = {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"}


def _classify_degree_heading(heading_text: str) -> Optional[str]:
    low = heading_text.strip().lower()
    if not low:
        return None
    if "disciplinary communication" in low or "(dc)" in low or low == "dc requirement":
        return "DC"
    if (
        "comprehensive" in low
        or "senior exit" in low
        or "capstone" in low
        or "exit requirement" in low
    ):
        return "COMPREHENSIVE"
    if "elective" in low:
        return "ELECTIVES"
    if "lower-division" in low or "lower division" in low or "foundation" in low:
        return "LOWER_DIVISION"
    if (
        "upper-division" in low
        or "upper division" in low
        or "core course" in low
        or "major core" in low
    ):
        return "UPPER_DIVISION"
    return None


def _extract_codes_from_text(blob: str) -> List[str]:
    found: List[str] = []
    for match in _COURSE_CODE_RE.finditer(blob.upper()):
        dept, num = match.group(1), match.group(2)
        if dept in _ROMAN_NUMERALS:
            continue
        code = f"{dept} {num}"
        if code not in found:
            found.append(code)
    return found


def extract_degree_course_groups(
    html: str,
    degree_title: str = "",
    url: str = "",
) -> Dict[str, Any]:
    """
    Extracts structured course lists for LOWER_DIVISION, UPPER_DIVISION, COMPREHENSIVE,
    DC, and ELECTIVES from <div id="degree-req"> <h4> / sc-RequiredCoursesHeading2 sections,
    returning { url, groups, scores } with max score retained for multi-listed courses.
    """
    _ = degree_title
    soup = BeautifulSoup(html, "html.parser")
    root = soup.find("div", id="degree-req") or soup.find("div", id="main") or soup.body or soup

    groups: Dict[str, List[str]] = {
        "LOWER_DIVISION": [],
        "UPPER_DIVISION": [],
        "COMPREHENSIVE": [],
        "DC": [],
        "ELECTIVES": [],
    }
    scores: Dict[str, int] = {}

    for h in root.find_all("h4"):
        group_key = _classify_degree_heading(h.get_text(" ", strip=True))
        if not group_key:
            continue

        section_codes: List[str] = []
        structured_nodes: List[Tag] = []
        fallback_texts: List[str] = []

        nxt = h.find_next_sibling()
        while nxt:
            if isinstance(nxt, Tag):
                if nxt.name in ("h2", "h3", "h4"):
                    break
                structured_nodes.extend(nxt.select("td.sc-coursenumber"))
                if not nxt.select("td.sc-coursenumber"):
                    structured_nodes.extend(nxt.select("a.sc-courselink"))
                txt = nxt.get_text(" ", strip=True)
                if txt and "except for" not in txt.lower():
                    fallback_texts.append(txt)
            nxt = nxt.find_next_sibling()

        if structured_nodes:
            for node in structured_nodes:
                parent_text = node.parent.get_text(" ", strip=True).lower() if node.parent else ""
                if "except for" in parent_text:
                    continue
                for code in _extract_codes_from_text(node.get_text(" ", strip=True)):
                    if code not in section_codes:
                        section_codes.append(code)
        else:
            for code in _extract_codes_from_text(" ".join(fallback_texts)):
                if code not in section_codes:
                    section_codes.append(code)

        tier_score = DEGREE_GROUP_SCORES[group_key]
        for code in section_codes:
            if code not in groups[group_key]:
                groups[group_key].append(code)
            if tier_score > scores.get(code, 0):
                scores[code] = tier_score

    return {
        "url": url,
        "groups": groups,
        "scores": scores,
    }


def _has_populated_groups(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    groups = entry.get("groups")
    if isinstance(groups, dict) and any(
        isinstance(groups.get(g), list) and len(groups.get(g, [])) > 0 for g in DEGREE_GROUP_SCORES
    ):
        return True
    scores = entry.get("scores")
    return isinstance(scores, dict) and len(scores) > 0


def load_degree_course_scores(major: str, json_path: Optional[str] = None) -> Dict[str, int]:
    """
    Loads {course_code: group_score} strictly for LOWER_DIVISION, UPPER_DIVISION,
    COMPREHENSIVE, DC, and ELECTIVES of the student's selected major.
    """
    target = json_path or DEFAULT_DEGREE_GROUPS_PATH
    if not major or not os.path.exists(target):
        return {}
    try:
        with open(target, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}

    major_norm = major.strip().lower()
    entry = None
    for key, val in data.items():
        if key.strip().lower() == major_norm:
            entry = val
            break
    if entry is None:
        candidates = [
            (key.strip().lower(), val)
            for key, val in data.items()
            if _has_populated_groups(val)
            and (major_norm in key.strip().lower() or key.strip().lower() in major_norm)
        ]
        if candidates:
            candidates.sort(
                key=lambda item: (
                    item[0] == f"{major_norm} b.s.",
                    item[0].startswith(major_norm),
                    "b.s." in item[0],
                ),
                reverse=True,
            )
            entry = candidates[0][1]
    if not isinstance(entry, dict):
        return {}

    groups = entry.get("groups")
    if isinstance(groups, dict):
        allocated: Dict[str, int] = {}
        for group_key, tier_score in DEGREE_GROUP_SCORES.items():
            for raw_code in groups.get(group_key) or []:
                code = str(raw_code).strip().upper()
                if code and tier_score > allocated.get(code, 0):
                    allocated[code] = tier_score
        if allocated:
            return allocated

    raw_scores = entry.get("scores", {})
    if not isinstance(raw_scores, dict):
        return {}
    valid_tier_values = set(DEGREE_GROUP_SCORES.values())
    return {
        str(k).strip().upper(): int(v)
        for k, v in raw_scores.items()
        if str(k).strip() and int(v) in valid_tier_values
    }


def extract_degree_links(
    html: str, base_url: str = "https://catalog.ucsc.edu"
) -> List[Dict[str, str]]:
    """
    Parses hyperlinks from the Bachelor's Degrees index page.
    Returns list of {'title': str, 'url': str}.
    """
    soup = BeautifulSoup(html, "html.parser")
    degrees = []
    seen_urls = set()

    for a in soup.find_all("a", href=True):
        raw_href = a.get("href")
        href = (raw_href[0] if isinstance(raw_href, list) else str(raw_href or "")).strip()
        title = a.get_text(strip=True)

        if not href or not title:
            continue

        if any(
            kw in href.lower()
            for kw in ["academic-units", "bachelors-degrees", "computer-science", "engineering"]
        ):
            full_url = urljoin(base_url, href)
            if full_url not in seen_urls:
                seen_urls.add(full_url)
                degrees.append(
                    {
                        "title": title,
                        "url": full_url,
                    }
                )

    return degrees


def extract_degree_chunks_from_html(
    html: str,
    degree_title: str,
    concentration: str = "General",
    url: str = "",
) -> List[Dict[str, Any]]:
    """
    Chunks a degree requirements page on .expand containers and HTML headings (h2, h3, h4).
    Applies sliding window overlap for sections exceeding MAX_WORDS.
    """
    soup = BeautifulSoup(html, "html.parser")

    # Decompose unwanted elements
    for element in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        element.decompose()

    degree_root = (
        soup.find("div", id="degree-req")
        or soup.find("div", id="main")
        or soup.find("div", id=re.compile(r"^degree-req|^content", re.I))
        or soup.body
        or soup
    )

    sections: List[Dict[str, str]] = []

    # First look for .expand elements
    expand_elements = degree_root.find_all(class_=re.compile(r"\bexpand\b", re.I))
    if expand_elements:
        for elem in expand_elements:
            heading_el = elem.find(["h2", "h3", "h4", "h5", "button", "span"])
            h_text = heading_el.get_text(strip=True) if heading_el else "Requirements Section"
            body_text = elem.get_text(separator="\n", strip=True)
            if body_text:
                sections.append(
                    {
                        "heading": h_text,
                        "text": body_text,
                    }
                )

    # If no .expand blocks found, fall back to heading-based sectioning
    if not sections:
        headings = degree_root.find_all(["h2", "h3", "h4"])
        for h in headings:
            h_text = h.get_text(strip=True)
            content_lines = []
            for sib in h.next_siblings:
                if isinstance(sib, Tag):
                    if sib.name in ["h2", "h3", "h4"]:
                        break
                    txt = sib.get_text(separator=" ", strip=True)
                    if txt:
                        content_lines.append(txt)
            if content_lines:
                sections.append(
                    {
                        "heading": h_text,
                        "text": "\n".join(content_lines),
                    }
                )

    # Fallback if neither produced sections
    if not sections:
        raw_text = degree_root.get_text(separator="\n", strip=True)
        if raw_text:
            sections.append(
                {
                    "heading": "General Requirements",
                    "text": raw_text,
                }
            )

    # Chunk each section with sliding window
    chunks: List[Dict[str, Any]] = []
    chunk_index = 0

    for sec in sections:
        heading = sec["heading"]
        words = sec["text"].split()
        if not words:
            continue

        start = 0
        while start < len(words):
            end = min(start + MAX_WORDS, len(words))
            content = " ".join(words[start:end])

            chunk_id = f"{re.sub(r'[^a-zA-Z0-9]+', '_', degree_title.lower())}_{re.sub(r'[^a-zA-Z0-9]+', '_', concentration.lower())}_{chunk_index}"
            full_text = f"Degree: {degree_title} | Concentration: {concentration} | Section: {heading}\n{content}"

            chunks.append(
                {
                    "id": chunk_id,
                    "text": full_text,
                    "degree_title": degree_title,
                    "concentration": concentration,
                    "section_heading": heading,
                    "url": url,
                    "chunk_index": chunk_index,
                }
            )
            chunk_index += 1

            if end >= len(words):
                break
            start = end - OVERLAP

    return chunks
