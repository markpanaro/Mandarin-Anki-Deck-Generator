#!/usr/bin/env python3
"""Simple Mandarin list -> Anki .apkg generator.

Input: one Mandarin word/phrase per line.
Output: an Anki .apkg deck with Hanzi on front, pinyin + English + audio on back.

English behavior:
- First tries CC-CEDICT for dictionary definitions.
- If not found and --translate-missing is used, uses Argos Translate as a phrase/sentence fallback.
"""

import argparse
import asyncio
import gzip
import hashlib
import html
import re
import zipfile
from pathlib import Path
from typing import Iterable, Iterator

import edge_tts
import genanki
from pypinyin import Style, lazy_pinyin


VOICE = "zh-CN-XiaoxiaoNeural"
CEDICT_RE = re.compile(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/$")


def stable_id(text: str) -> int:
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16)


def note_guid(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def normalize_terms(lines: Iterable[str]) -> list[str]:
    seen = set()
    terms = []

    for line in lines:
        text = line.strip()
        if not text:
            continue

        # If pasted from Sheets/Excel with multiple columns, take the first cell.
        if "\t" in text:
            text = text.split("\t", 1)[0].strip()

        if text and text not in seen:
            seen.add(text)
            terms.append(text)

    return terms


def read_terms(path: Path) -> list[str]:
    return normalize_terms(path.read_text(encoding="utf-8").splitlines())


def iter_cedict_lines(path: Path) -> Iterator[str]:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            yield from f
        return

    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".txt", ".u8", ".utf8"))]
            if not names:
                raise ValueError(f"No CC-CEDICT text file found inside {path}")
            with zf.open(names[0]) as f:
                for raw_line in f:
                    yield raw_line.decode("utf-8")
        return

    with path.open("r", encoding="utf-8") as f:
        yield from f


def load_cedict(path: Path) -> dict[str, str]:
    definitions = {}

    for line in iter_cedict_lines(path):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        match = CEDICT_RE.match(line)
        if not match:
            continue

        traditional, simplified, _pinyin, defs = match.groups()
        meanings = [d.strip() for d in defs.split("/") if d.strip()]
        english = "; ".join(meanings[:2])

        definitions.setdefault(simplified, english)
        definitions.setdefault(traditional, english)

    return definitions


def make_pinyin(text: str) -> str:
    return " ".join(lazy_pinyin(text, style=Style.TONE, strict=False))


def audio_filename(text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    return f"zh_{digest}.mp3"


async def make_audio(text: str, output_path: Path) -> None:
    if output_path.exists():
        return

    tts = edge_tts.Communicate(text=text, voice=VOICE)
    await tts.save(str(output_path))


def install_argos_zh_en_if_needed() -> None:
    """Install the Argos zh->en package if it is not already installed."""
    try:
        import argostranslate.package
        import argostranslate.translate
    except ImportError as exc:
        raise SystemExit(
            "Argos Translate is not installed. Run this first:\n"
            "pip install argostranslate"
        ) from exc

    installed = argostranslate.translate.get_installed_languages()
    zh = next((lang for lang in installed if lang.code == "zh"), None)
    en = next((lang for lang in installed if lang.code == "en"), None)

    if zh and en:
        try:
            zh.get_translation(en)
            return
        except Exception:
            pass

    print("Installing Argos Chinese -> English translation package. This may take a few minutes...")
    argostranslate.package.update_package_index()
    available = argostranslate.package.get_available_packages()
    package = next((p for p in available if p.from_code == "zh" and p.to_code == "en"), None)

    if package is None:
        raise SystemExit("Could not find an Argos zh->en package.")

    package_path = package.download()
    argostranslate.package.install_from_path(package_path)


def translate_with_argos(text: str) -> str:
    import argostranslate.translate

    translated = argostranslate.translate.translate(text, "zh", "en").strip()
    return translated or "[translation not found]"


def make_model() -> genanki.Model:
    return genanki.Model(
        stable_id("simple-mandarin-audio-model-v2"),
        "Simple Mandarin Audio Card",
        fields=[
            {"name": "Hanzi"},
            {"name": "Pinyin"},
            {"name": "English"},
            {"name": "Audio"},
        ],
        templates=[
            {
                "name": "Card 1",
                "qfmt": "<div class='hanzi'>{{Hanzi}}</div>",
                "afmt": """
{{FrontSide}}
<hr id="answer">
<div class="pinyin">{{Pinyin}}</div>
<div class="english">{{English}}</div>
<div class="audio">{{Audio}}</div>
""",
            }
        ],
        css="""
.card {
  font-family: Arial, sans-serif;
  text-align: center;
  font-size: 24px;
}
.hanzi {
  font-size: 48px;
  margin: 24px 0;
}
.pinyin {
  font-size: 28px;
  margin: 12px 0;
}
.english {
  font-size: 24px;
  margin: 12px 0;
}
.audio {
  margin-top: 16px;
}
""",
    )


class StableNote(genanki.Note):
    @property
    def guid(self) -> str:
        return note_guid(self.fields[0])


async def build_deck(
    input_file: Path,
    cedict_file: Path,
    deck_name: str,
    output_file: Path,
    translate_missing: bool,
) -> None:
    terms = read_terms(input_file)
    if not terms:
        raise SystemExit("No Mandarin terms found in input file.")

    print("Loading CC-CEDICT...")
    definitions = load_cedict(cedict_file)

    if translate_missing:
        install_argos_zh_en_if_needed()

    media_dir = output_file.parent / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    model = make_model()
    deck = genanki.Deck(stable_id(deck_name), deck_name)
    media_files = []
    translated_phrases = []
    missing_english = []

    print("Creating cards and audio...")
    for term in terms:
        pinyin = make_pinyin(term)
        english = definitions.get(term, "")

        if not english and translate_missing:
            english = translate_with_argos(term)
            translated_phrases.append(term)

        if not english:
            english = "[definition not found]"
            missing_english.append(term)

        filename = audio_filename(term)
        audio_path = media_dir / filename
        await make_audio(term, audio_path)
        media_files.append(str(audio_path))

        note = StableNote(
            model=model,
            fields=[
                html.escape(term),
                html.escape(pinyin),
                html.escape(english),
                f"[sound:{filename}]",
            ],
        )
        deck.add_note(note)

    package = genanki.Package(deck)
    package.media_files = media_files
    output_file.parent.mkdir(parents=True, exist_ok=True)
    package.write_to_file(str(output_file))

    print()
    print(f"Created {len(terms)} cards")
    print(f"Anki package: {output_file}")
    print(f"Audio cache:   {media_dir}")

    if translated_phrases:
        print(f"Used Argos translation fallback for {len(translated_phrases)} item(s).")

    if missing_english:
        print()
        print(f"English not found for {len(missing_english)} item(s):")
        for item in missing_english[:20]:
            print(f"- {item}")
        if len(missing_english) > 20:
            print(f"...and {len(missing_english) - 20} more")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create Mandarin Anki cards from a text list.")
    parser.add_argument("--input", required=True, type=Path, help="Text file with one Mandarin item per line")
    parser.add_argument("--cedict", required=True, type=Path, help="Path to CC-CEDICT .txt, .gz, or .zip file")
    parser.add_argument("--deck", default="Mandarin::Imported", help="Anki deck name")
    parser.add_argument("--output", default=Path("out/mandarin.apkg"), type=Path, help="Output .apkg file")
    parser.add_argument(
        "--translate-missing",
        action="store_true",
        help="Use Argos Translate for phrases/sentences not found in CC-CEDICT",
    )
    args = parser.parse_args()

    asyncio.run(
        build_deck(
            input_file=args.input,
            cedict_file=args.cedict,
            deck_name=args.deck,
            output_file=args.output,
            translate_missing=args.translate_missing,
        )
    )


if __name__ == "__main__":
    main()
