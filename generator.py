import asyncio
import os
from dataclasses import dataclass
import gzip
import hashlib
import html
import logging
import re
import zipfile
from pathlib import Path
from typing import Iterable, Iterator

from dotenv import load_dotenv
import edge_tts
import genanki
from lara_sdk import Credentials, Translator
from pypinyin import Style, lazy_pinyin, load_phrases_dict
from pypinyin.contrib.tone_convert import to_tone

VOICE = "zh-TW-HsiaoChenNeural"
CEDICT_RE = re.compile(r"^(\S+)\s+(\S+)\s+\[(.*?)\]\s+/(.*)/$")
CEDICT_TAIWAN_RE = re.compile(r"Taiwan pr\. \[([^\]]+)\]")
# CC-CEDICT lists some words more than once; these openings are not what a
# learner wants to see when a better entry for the same word exists.
WEAK_DEFINITION_RE = re.compile(r"(surname |(\w+ )?variant of |see |used in |abbr\. for )")

TRANSLATION_FAILED = "[translation failed]"
MAX_LARA_FAILURES_IN_A_ROW = 3
AUDIO_ATTEMPTS = 3
AUDIO_RETRY_DELAY_SECONDS = 1

_cedict_pinyin_loaded = False

logger = logging.getLogger(__name__)


class GeneratorError(Exception):
    """An expected problem whose message is safe to show to the user."""


@dataclass
class PreparedCard:
    hanzi: str
    pinyin: str
    english: str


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
    # "utf-8-sig" also accepts files that start with a byte order mark (BOM).
    return normalize_terms(path.read_text(encoding="utf-8-sig").splitlines())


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
    weak_words = set()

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
        is_weak = not meanings or bool(WEAK_DEFINITION_RE.match(meanings[0]))

        for word in (simplified, traditional):
            # Keep the first entry, unless it is weak and this one is better.
            if word not in definitions or (word in weak_words and not is_weak):
                definitions[word] = english

                if is_weak:
                    weak_words.add(word)
                else:
                    weak_words.discard(word)

    return definitions


def cedict_to_tone_marks(
    cedict_pinyin: str,
    length: int,
    allow_neutral: bool,
) -> list[list[str]] | None:
    """Convert CC-CEDICT pinyin ("yin2 hang2") to pypinyin's phrase format.

    Returns None for anything we should leave to pypinyin's own rules: a
    syllable count that does not match the word, symbols, etc. Main
    CC-CEDICT readings are not allowed neutral tones, because it writes
    xie4 xie5 where pypinyin's xiè xiè is more accurate, at least for Taiwan.
    """
    syllables = cedict_pinyin.split()
    if len(syllables) != length:
        return None

    allowed_tones = "12345" if allow_neutral else "1234"
    converted = []

    for syllable in syllables:
        letters = syllable[:-1].replace("u:", "v")
        has_vowel = any(letter in "aeiouv" for letter in letters)
        if not letters.isalpha() or not has_vowel or syllable[-1] not in allowed_tones:
            return None
        converted.append([to_tone(syllable.replace("u:", "v").lower())])

    return converted


def load_cedict_pinyin(path: Path) -> None:
    """Teach pypinyin the Traditional phrase readings listed in CC-CEDICT.

    pypinyin's built-in phrase data is mostly Simplified, so Traditional words
    such as 銀行 are read one character at a time (yín xíng). Where CC-CEDICT
    gives one clear reading we use it, and where it notes a Taiwan
    pronunciation we use that. Words with conflicting or alternate readings,
    and anything containing 一 or 不 (tone sandhi changes), are left to pypinyin.
    Runs once per process.
    """
    global _cedict_pinyin_loaded

    if _cedict_pinyin_loaded:
        return

    readings = {}
    phrases = {}

    for line in iter_cedict_lines(path):
        match = CEDICT_RE.match(line.strip())
        if not match:
            continue

        word, _simplified, cedict_pinyin, defs = match.groups()
        if len(word) < 2 or "一" in word or "不" in word:
            continue

        readings.setdefault(word, set()).add(cedict_pinyin)

        taiwan = CEDICT_TAIWAN_RE.findall(defs)
        if len(taiwan) == 1:
            converted = cedict_to_tone_marks(taiwan[0], len(word), allow_neutral=True)
        elif "also pr." in defs:
            converted = None
        else:
            converted = cedict_to_tone_marks(cedict_pinyin, len(word), allow_neutral=False)

        if converted:
            phrases[word] = converted

    load_phrases_dict(
        {word: p for word, p in phrases.items() if len(readings[word]) == 1}
    )
    _cedict_pinyin_loaded = True


def make_pinyin(text: str) -> str:
    pinyin = " ".join(lazy_pinyin(text, style=Style.TONE, strict=False))
    # pypinyin returns punctuation as its own token, so joining the pieces with
    # spaces leaves stray spaces around it. Tidy those up.
    pinyin = re.sub(r"\s+", " ", pinyin)
    pinyin = re.sub(r" ([，。！？；：、,.!?;:…”’」』）》)\]])", r"\1", pinyin)
    pinyin = re.sub(r"([“‘「『（《(\[]) ", r"\1", pinyin)
    return pinyin.strip()


def audio_filename(text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    return f"zh_{digest}.mp3"


def has_speakable_text(text: str) -> bool:
    """True if the text has at least one letter, digit or Chinese character."""
    return any(char.isalnum() for char in text)


def anki_field(text: str) -> str:
    """Make text safe to store in an Anki card field."""
    # "[" is written as an HTML entity so Anki cannot read text such as
    # "[sound:...]" as a command. It still displays as "[".
    return html.escape(text).replace("[", "&#91;")


def looks_like_mp3(path: Path) -> bool:
    """Check the file starts like an MP3: an ID3 tag or an audio frame header."""
    with path.open("rb") as file:
        start = file.read(3)

    if start == b"ID3":
        return True

    # An MP3 audio frame starts with 11 set bits (0xFF, then 0xE0 or higher).
    return len(start) >= 2 and start[0] == 0xFF and (start[1] & 0xE0) == 0xE0


async def make_audio(text: str, output_path: Path) -> None:
    if output_path.exists():
        if looks_like_mp3(output_path):
            return

        # A cached file that is not audio would be put into the deck as it is.
        output_path.unlink()

    for attempt in range(1, AUDIO_ATTEMPTS + 1):
        try:
            tts = edge_tts.Communicate(text=text, voice=VOICE)
            await tts.save(str(output_path))

            if not looks_like_mp3(output_path):
                raise ValueError("The audio service did not return an MP3 file.")

            return
        except Exception as error:
            # A failed save can leave an empty file that would later look cached.
            output_path.unlink(missing_ok=True)

            if attempt == AUDIO_ATTEMPTS:
                logger.exception("Audio generation failed for %r", text)
                raise GeneratorError(
                    "The audio service did not respond. Please try again."
                ) from error

            logger.warning("Audio attempt %d failed for %r; retrying", attempt, text)
            await asyncio.sleep(AUDIO_RETRY_DELAY_SECONDS)


def create_lara_translator() -> Translator:
    load_dotenv()

    access_key_id = os.getenv("LARA_ACCESS_KEY_ID")
    access_key_secret = os.getenv("LARA_ACCESS_KEY_SECRET")

    if not access_key_id or not access_key_secret:
        # The setup details go to the log, not to the person using the site.
        logger.error(
            "Lara credentials are not configured. "
            "Set LARA_ACCESS_KEY_ID and LARA_ACCESS_KEY_SECRET."
        )
        raise GeneratorError(
            "Lara translation is not available. "
            "Untick the Lara option or try again later."
        )
    
    credentials = Credentials(
        access_key_id=access_key_id,
        access_key_secret=access_key_secret,
    )

    return Translator(credentials)


def translate_with_lara(translator: Translator, text: str) -> str:
    result = translator.translate(
        text,
        source="zh-TW",
        target="en-US",
        style="fluid",
        no_trace=True,
    )

    translated = result.translation.strip()
    return translated or "[translation not found]"


def prepare_cards(
    terms: list[str],
    cedict_file: Path,
    translate_missing: bool,
) -> tuple[list[PreparedCard], int]:
    if not terms:
        raise GeneratorError("No Mandarin terms found.")

    for term in terms:
        if not has_speakable_text(term):
            raise GeneratorError(
                f"\"{term}\" has no text to pronounce. Remove it and try again."
            )

    print("Loading CC-CEDICT...")
    definitions = load_cedict(cedict_file)
    load_cedict_pinyin(cedict_file)

    translator = create_lara_translator() if translate_missing else None

    cards = []
    translated_phrases = []
    failed_translations = []
    missing_english = []
    lara_failures_in_a_row = 0
    lara_stopped = False

    for term in terms:
        card_pinyin = make_pinyin(term)
        english = definitions.get(term, "")

        if not english and translate_missing:
            if lara_stopped:
                english = TRANSLATION_FAILED
                failed_translations.append(term)
            else:
                try:
                    english = translate_with_lara(translator, term)
                    translated_phrases.append(term)
                    lara_failures_in_a_row = 0
                except Exception:
                    logger.exception("Lara translation failed for %r", term)
                    english = TRANSLATION_FAILED
                    failed_translations.append(term)
                    lara_failures_in_a_row += 1
                    lara_stopped = lara_failures_in_a_row >= MAX_LARA_FAILURES_IN_A_ROW

        if not english:
            english = "[definition not found]"
            missing_english.append(term)

        cards.append(
            PreparedCard(
                hanzi=term,
                pinyin=card_pinyin,
                english=english,
            )
        )

    if translated_phrases:
        print(f"Used Lara translation fallback for {len(translated_phrases)} item(s).")

    if failed_translations:
        print(f"Lara translation failed for {len(failed_translations)} item(s).")

        # Nothing was translated, so the service itself is the problem.
        if not translated_phrases:
            raise GeneratorError(
                "The translation service is not responding. "
                "Untick the Lara option or try again later."
            )

    if missing_english:
        print()
        print(f"English not found for {len(missing_english)} item(s):")
        for item in missing_english[:20]:
            print(f"- {item}")
        if len(missing_english) > 20:
            print(f"...and {len(missing_english) - 20} more")

    return cards, len(translated_phrases)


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
    cards: list[PreparedCard],
    deck_name: str,
    output_file: Path,
) -> None:
    if not cards:
        raise GeneratorError("No cards to build.")

    media_dir = output_file.parent / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    model = make_model()
    deck = genanki.Deck(stable_id(deck_name), deck_name)
    media_files = []

    print("Creating cards and audio...")

    for card in cards:
        filename = audio_filename(card.hanzi)
        audio_path = media_dir / filename

        await make_audio(card.hanzi, audio_path)
        media_files.append(str(audio_path))

        note = StableNote(
            model=model,
            fields=[
                anki_field(card.hanzi),
                anki_field(card.pinyin),
                anki_field(card.english),
                f"[sound:{filename}]",
            ],
        )
        deck.add_note(note)

    package = genanki.Package(deck)
    package.media_files = media_files

    output_file.parent.mkdir(parents=True, exist_ok=True)
    package.write_to_file(str(output_file))

    print()
    print(f"Created {len(cards)} cards")
    print(f"Anki package: {output_file}")
    print(f"Audio cache:   {media_dir}")