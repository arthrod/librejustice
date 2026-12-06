"""Track the publisher's deleted markup, including Word's exported CSS classes."""

import re

from overlay.ingest.core.runner import IncompleteInventoryError

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
CLOSE_PARAGRAPH = frozenset("p div h1 h2 h3 h4 h5 h6 table tr td th li pre blockquote".split())
DECORATION = re.compile(r"(?:^|;)\s*text-decoration(?:-line)?\s*:\s*([^;}]+)", re.I)


def decoration(style):
    declarations = DECORATION.findall(style)
    if declarations:
        return "line-through" in declarations[-1].lower().split()


class StrikeMarkup:
    def __init__(self):
        self.stack = []
        self.rules = []
        self.seen = False

    @property
    def struck(self):
        return bool(self.stack and self.stack[-1][1])

    def stylesheet(self, css):
        for selectors, declarations in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            value = decoration(declarations)
            if value is None:
                continue
            for selector in selectors.split(","):
                match = re.fullmatch(r"\s*([a-zA-Z][\w-]*)?\.([\w-]+)\s*", selector)
                if match:
                    self.rules.append((match[1].lower() if match[1] else None, match[2], value))

    def start(self, tag, attrs):
        if tag in VOID:
            return
        if tag in CLOSE_PARAGRAPH:
            self.end("p")
        marked = tag in {"s", "strike", "del"}
        value = decoration(attrs.get("style") or "")
        if value is None and self.rules:
            classes = (attrs.get("class") or "").split()
            # A tag-qualified class selector outranks one with only a class.
            matches = [(name is not None, i, v) for i, (name, cls, v) in enumerate(self.rules)
                       if cls in classes and name in (None, tag)]
            if matches:
                value = max(matches)[2]
        marked = marked or bool(value)
        self.seen |= marked
        self.stack.append((tag, self.struck or marked))

    def end(self, tag):
        if tag in {"body", "html"} and self.struck:
            raise IncompleteInventoryError("unclosed deletion obscures remaining ALESP text")
        # Ending an ancestor also closes an unterminated inline strike. A del
        # wrapping several complete paragraphs remains active until its own end.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return
