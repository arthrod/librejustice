"""A locale change must keep users' correspondence with the documented operator."""
import re
from collections import Counter

MAILBOX = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}"
PLACEHOLDER_DOMAINS = ("exemple.fr", "exemplo.com.br")


def test_ptbr_preserves_operator_mailboxes(repo_root):
    for module in ("legal", "feedback"):
        upstream = (repo_root / f"packages/lj-web/src/i18n/fr/{module}.rs").read_text()
        localized = (repo_root / f"overlay/locales/pt-BR/{module}.json").read_text()
        up = Counter(
            m for m in re.findall(MAILBOX, upstream)
            if not m.endswith(PLACEHOLDER_DOMAINS)
        )
        loc = Counter(
            m for m in re.findall(MAILBOX, localized)
            if not m.endswith(PLACEHOLDER_DOMAINS)
        )
        assert loc == up
