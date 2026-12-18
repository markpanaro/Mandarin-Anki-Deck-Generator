#!/usr/bin/env python3
"""Simple Mandarin list -> Anki .apkg generator.

Input: one Mandarin word/phrase per line.
Output: an Anki .apkg deck with Hanzi on front, pinyin + English + audio on back.

English behavior:
- First tries CC-CEDICT for dictionary definitions.
- If not found and --translate-missing is used, uses Lara Translate as a phrase/sentence fallback.
"""

import argparse
import asyncio
from pathlib import Path

from generator import GeneratorError, build_deck, prepare_cards, read_terms


def main() -> None:
    parser = argparse.ArgumentParser(description="Create Mandarin Anki cards from a text list.")
    parser.add_argument("--input", required=True, type=Path, help="Text file with one Mandarin item per line")
    parser.add_argument("--cedict", required=True, type=Path, help="Path to CC-CEDICT .txt, .gz, or .zip file")
    parser.add_argument("--deck", default="Mandarin::Imported", help="Anki deck name")
    parser.add_argument("--output", default=Path("out/mandarin.apkg"), type=Path, help="Output .apkg file")
    parser.add_argument(
        "--translate-missing",
        action="store_true",
        help="Use Lara for phrases/sentences not found in CC-CEDICT",
    )
    args = parser.parse_args()

    try:
        terms = read_terms(args.input)

        cards, _ = prepare_cards(
            terms=terms,
            cedict_file=args.cedict,
            translate_missing=args.translate_missing,
        )

        asyncio.run(
            build_deck(
                cards=cards,
                deck_name=args.deck,
                output_file=args.output,
            )
        )
    except GeneratorError as error:
        raise SystemExit(error)


if __name__ == "__main__":
    main()
