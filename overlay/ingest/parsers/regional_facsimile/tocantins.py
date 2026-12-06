"""Normalize the three kinds of publisher annotations in ANA's Lei 1.307 copy."""
import re

from overlay.ingest.parsers.regional_html.article_blocks import article_blocks


def annotated_body(body, expected):
    articles = article_blocks(body, expected)
    by_number = {article["number"]: article for article in articles}
    text = "\n".join(body)

    article = by_number["9"]
    added, note = article["text"].rsplit("\n", 1)
    article["editorial_notes"] = [note.removeprefix("*")]
    operative = added.replace("*Parágrafo único.", "Parágrafo único.")
    text = text.replace(article["text"], operative, 1)
    article["text"] = operative

    # Lei 2.097 removed only the sole paragraph. The caput and I–IV survive.
    article = by_number["31"]
    retained, paragraph = article["text"].split("\nParágrafo único.", 1)
    article["editorial_notes"] = ["Parágrafo único. " + " ".join(paragraph.split())]
    text = text.replace(article["text"], retained, 1)
    article["text"] = retained

    # Lei 2.089 removed both articles, including every subdivision of art. 39.
    for number in ("38", "39"):
        article = by_number[number]
        annotated = " ".join(article["text"].split())
        # Each subdivision ends with its own parenthesized publisher citation.
        notes = re.findall(r".*?\(Revogado [^()]+\)", annotated)
        if "".join(notes) != annotated:
            raise ValueError("Incomplete Tocantins repeal annotation")
        article["editorial_notes"] = [note.strip() for note in notes]
        marker = f"Art. {number}."
        text = text.replace(article["text"], marker, 1)
        article["text"] = marker
    return text, articles
