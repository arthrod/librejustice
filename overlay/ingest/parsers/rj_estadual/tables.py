"""Preserve ALERJ table cells, including parallel line lists inside one row."""
from html import escape
import re

from overlay.ingest.parsers.state_act_capture import plain


def legal_text(fragment):
    def render_table(match):
        lines = []
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", match[0], re.I | re.S):
            columns = []
            for attrs, cell in re.findall(r"<t[dh]\b([^>]*)>(.*?)</t[dh]>", row, re.I | re.S):
                if re.search(r'\b(?:rowspan|colspan)\s*=\s*["\x27]?(?!1\b)\d+', attrs, re.I):
                    raise ValueError("merged ALERJ table cells require review")
                values = [plain(line) for line in re.split(r"<br\b[^>]*>", cell, flags=re.I)]
                while len(values) > 1 and not values[-1]:
                    values.pop()
                columns.append(values)
            if not columns or not any(any(column) for column in columns):
                continue
            if (len(columns) == 2 and len(columns[0]) == 2 and len(columns[1]) == 1
                    and re.fullmatch(r"\([^()]+\)", columns[0][1])
                    and re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", columns[1][0])):
                columns[0] = [" ".join(columns[0])]
            if len({len(column) for column in columns}) != 1:
                raise ValueError("unaligned ALERJ table cells require review")
            lines.extend(" | ".join(cells) for cells in zip(*columns))
        return "<br>" + "<br>".join(escape(line) for line in lines) + "<br>"
    return plain(re.sub(r"<table\b[^>]*>.*?</table>", render_table, fragment, flags=re.I | re.S))
