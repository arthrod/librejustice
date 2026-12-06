"""Audit the state Casa Civil workbook. Run with uv run --with openpyxl."""
from collections import Counter
from datetime import date

from openpyxl import load_workbook


def audit(path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    result = {}
    try:
        for sheet, start, idx in (("LEIS ", 2, 0), ("LEI COMPLEMENTAR", 3, 1)):
            count = Counter()
            years = Counter()
            numbers = Counter()
            for row in workbook[sheet].iter_rows(min_row=start, values_only=True):
                number = row[idx]
                if number is None or not str(number).strip():
                    if any(str(x).strip() for x in row[idx + 1:] if x is not None):
                        count["unidentified_rows_with_data"] += 1
                    continue
                count["rows_with_identifier"] += 1
                if isinstance(number, int):
                    numbers[number] += 1
                else:
                    count["annotated_or_nonnumeric_identifier"] += 1
                publication = row[idx + 1]
                year = str(publication.year) if isinstance(publication, date) else "unresolved"
                years[year] += 1
            result[sheet.strip()] = {
                **count, "distinct_integer_numbers": len(numbers),
                "duplicate_integer_observations": sum(v - 1 for v in numbers.values()),
                "publication_years": dict(sorted(years.items())),
            }
    finally:
        workbook.close()
    return result


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook")
    print(json.dumps(audit(parser.parse_args().workbook), indent=2, ensure_ascii=False))
