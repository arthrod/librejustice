"""Article boundaries and heading hierarchy shared by Brazilian statutory sources."""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

_FEDERAL_START = re.compile(
    r"^(?i:art(?:igo)?)\.?\s*(?:[-–—]\s*(?=\d+[º°]))?"
    r"(?P<num>(?:[lL](?=\d)|\d)(?:\d{0,2}(?:\.\d{3})+|\d*))"
    r"(?P<ord>\s*[º°]|o)?"
    r"(?P<suffix>(?:-[A-Za-z]+)*)"
    r"(?:\s+(?=\.(?!\d)))?(?P<rest>.*)$"
)
_ALESP_START = re.compile(
    r"^(?:Artigo|Art\.?)\s*"
    r"(?P<num>\d+(?:\.\d{3})*)"
    r"(?P<ord>\.?[ºo°])?"
    r"(?P<suffix>(?:-[A-Za-z]+)*)"
    r"(?P<rest>.*)$",
    re.IGNORECASE,
)

_HEADING_RE = re.compile(
    r"^(LIVRO|T[ÍI]TULO|CAP[ÍI]TULO|SE[ÇC][ÃA]O|SUBSE[ÇC][ÃA]O|PARTE|PRE[ÂA]MBULO|"
    r"DISPOSI[ÇC][ÕO]ES\s+(?:GERAIS|FINAIS|TRANSIT[ÓO]RIAS|PRELIMINARES)|ATO\s+DAS\s+DISPOSI[ÇC][ÕO]ES)\b",
    re.IGNORECASE,
)


def strip_accents_upper(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).upper()


def classify_heading(para: str) -> tuple[int, str] | None:
    if len(para) > 220 or not _HEADING_RE.match(para):
        return None
    upper = strip_accents_upper(para)
    if upper.startswith("PREAMBULO"):
        return (0, "PREAMBULO")
    if upper.startswith("ATO DAS DISPOSICOES"):
        return (0, "ATO_DAS_DISPOSICOES")
    if upper.startswith("PARTE"):
        return (1, "PARTE")
    if upper.startswith("LIVRO"):
        return (1, "LIVRO")
    if upper.startswith("TITULO"):
        return (2, "TITULO")
    if upper.startswith("CAPITULO"):
        return (3, "CAPITULO")
    if upper.startswith("SECAO"):
        return (4, "SECAO")
    if upper.startswith("SUBSECAO"):
        return (5, "SUBSECAO")
    return (6, "DISPOSICOES")


@dataclass(frozen=True)
class ArticleGrammar:
    article_start: re.Pattern[str]
    nest_part_and_book: bool

    def match_article_start(self, para: str, *, allow_quoted: bool = False) -> str | None:
        """Return normalized article number if paragraph starts an article, else None."""
        candidate = para.lstrip()
        if allow_quoted and candidate.startswith(('"', "“")):
            candidate = candidate.lstrip('"“').lstrip()

        m = self.article_start.match(candidate)
        if not m:
            return None

        ord_mark = m.group("ord")
        rest = m.group("rest") or ""

        if rest.startswith("."):
            if re.match(r"^\.\d", rest):
                return None
        elif rest == "" or rest[0].isspace():
            after = rest.lstrip()
            if after:
                after_no_dash = re.sub(r"^[-–—]\s*", "", after)
                if after_no_dash and not (
                    after_no_dash[0].isupper() or after_no_dash[0] in '(["“'
                ):
                    return None
            elif not ord_mark:
                return None
        else:
            return None

        raw_num = m.group("num").replace(".", "")
        if raw_num.startswith(("l", "L")):
            raw_num = "1" + raw_num[1:]
        suffix = (m.group("suffix") or "").upper()
        return f"{raw_num}{suffix}"

    def push_heading(
        self, heading_stack: list[tuple[int, str, str]], para: str, heading_info: tuple[int, str],
    ) -> None:
        rank, kind = heading_info
        if rank >= 1:
            heading_stack[:] = [item for item in heading_stack if item[1] != "PREAMBULO"]
        if self.nest_part_and_book and kind in {"PARTE", "LIVRO"}:
            existing_idx = next(
                (idx for idx, (_, existing_kind, _) in enumerate(heading_stack) if existing_kind == kind),
                None,
            )
            if existing_idx is not None:
                del heading_stack[existing_idx:]
            else:
                while heading_stack and heading_stack[-1][0] > rank:
                    heading_stack.pop()
        else:
            while heading_stack and heading_stack[-1][0] >= rank:
                heading_stack.pop()
        heading_stack.append((rank, kind, para))


FEDERAL = ArticleGrammar(_FEDERAL_START, nest_part_and_book=True)
ALESP = ArticleGrammar(_ALESP_START, nest_part_and_book=False)


def start_article(number: str, text: str, headings: list[tuple[int, str, str]]) -> dict[str, Any]:
    article = {"number": number, "text": text, "history": "unavailable"}
    if headings:
        article["title_path"] = " > ".join(title for _, _, title in headings)
    return article


def append_paragraph(article: dict[str, Any], text: str) -> None:
    article["text"] += "\n" + text
