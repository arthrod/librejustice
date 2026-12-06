"""Evaluate publisher robots groups for the JusticaLivre product token."""

from fnmatch import fnmatchcase
from math import isfinite
import re
from urllib.parse import quote, urlsplit


def normalized(value):
    """Compare URI octets, decoding only percent-encoded unreserved characters."""
    value = quote(value, safe="/?:@!$&'()*+,;=[]%")
    def decode(match):
        char = chr(int(match[0][1:], 16))
        return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else match[0].upper()
    return re.sub(r"%[\da-fA-F]{2}", decode, value)


class Policy:
    def __init__(self, data):
        groups = []
        agents, directives = [], []
        recognized = False
        for original in data.splitlines():
            line = original.partition("#")[0].strip()
            if not line:
                continue
            name, sep, value = line.partition(":")
            if not sep:
                raise ValueError("unexpected robots response")
            name, value = name.strip().lower(), value.strip()
            if name == "user-agent":
                recognized = True
                if directives:
                    groups.append((agents, directives))
                    agents, directives = [], []
                agents.append(value.lower())
            elif name == "sitemap":
                recognized = True
            elif agents and name in ("allow", "disallow", "crawl-delay", "request-rate"):
                directives.append((name, value))
        groups.append((agents, directives))
        if not recognized and any(line.partition("#")[0].strip() for line in data.splitlines()):
            raise ValueError("unrecognized robots response")

        selected = [fields for names, fields in groups if "justicalivre" in names]
        if not selected:
            selected = [fields for names, fields in groups if "*" in names]
        self.rules = []
        self.interval = 1.0
        for fields in selected:
            for name, value in fields:
                if name == "crawl-delay":
                    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value) or not isfinite(float(value)):
                        raise ValueError("invalid robots crawl-delay")
                    self.interval = max(self.interval, float(value))
                elif name == "request-rate":
                    match = re.fullmatch(r"([1-9][0-9]*)\s*/\s*([1-9][0-9]*)", value)
                    if not match:
                        raise ValueError("invalid robots request-rate")
                    self.interval = max(self.interval, int(match[2]) / int(match[1]))
                elif value:
                    path = normalized(value)
                    anchored = path.endswith("$")
                    if anchored:
                        path = path[:-1]
                    # robots supports '*' only. Quote the other fnmatch metacharacters.
                    pattern = path.replace("[", "[[]").replace("?", "[?]")
                    if not anchored:
                        pattern += "*"
                    self.rules.append((pattern, len(path), name == "allow"))

    def permits(self, url):
        parts = urlsplit(url)
        target = normalized(parts.path or "/")
        if parts.query:
            target += "?" + normalized(parts.query)
        matches = ((size, allow) for pattern, size, allow in self.rules if fnmatchcase(target, pattern))
        return max(matches, default=(0, True))[1]
