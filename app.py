import asyncio
import tempfile
from pathlib import Path

from flask import Flask, abort, render_template, request, send_file
from werkzeug.utils import secure_filename

from generator import (
    GeneratorError,
    PreparedCard,
    build_deck,
    has_speakable_text,
    normalize_terms,
    prepare_cards,
)


app = Flask(__name__)
# A full deck is well under 2 MB; anything larger is refused before it is read.
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

BASE_DIR = Path(__file__).resolve().parent
CEDICT_FILE = BASE_DIR / "cedict_1_0_ts_utf-8_mdbg.txt"

MAX_CARDS = 100
MAX_TERM_CHARS = 100
MAX_DETAIL_CHARS = 1000
MAX_DECK_NAME_CHARS = 100


def check_prepare_limits(terms: list[str], deck_name: str) -> str | None:
    """Return a message for the first limit that is broken, or None."""
    if len(deck_name) > MAX_DECK_NAME_CHARS:
        return f"The deck name is longer than {MAX_DECK_NAME_CHARS} characters."

    if len(terms) > MAX_CARDS:
        return f"Too many items ({len(terms)}). The limit is {MAX_CARDS} per deck."

    for number, term in enumerate(terms, start=1):
        if len(term) > MAX_TERM_CHARS:
            return (
                f"Item {number} (starting \"{term[:10]}\") is longer than "
                f"{MAX_TERM_CHARS} characters."
            )

    return None


@app.route("/", methods=["GET", "POST"])
def index():
    raw_terms = ""
    deck_name = "Mandarin"
    translate_missing = True
    lara_count = 0
    cards = None
    error = None

    if request.method == "POST":
        raw_terms = request.form.get("terms", "")
        deck_name = request.form.get("deck_name", "").strip()
        translate_missing = "translate_missing" in request.form

        terms = normalize_terms(raw_terms.splitlines())

        if not terms:
            error = "Enter at least one Mandarin word, phrase, or sentence."
        else:
            error = check_prepare_limits(terms, deck_name)

        if not error:
            try:
                cards, lara_count = prepare_cards(
                    terms=terms,
                    cedict_file=CEDICT_FILE,
                    translate_missing=translate_missing,
                )
            except GeneratorError as exc:
                error = str(exc)
            except Exception:
                app.logger.exception("Card preparation failed")
                error = "Could not prepare the cards. Please try again."

    return render_template(
        "index.html",
        raw_terms=raw_terms,
        deck_name=deck_name,
        translate_missing=translate_missing,
        cards=cards,
        lara_count=lara_count,
        error=error,
    )


@app.errorhandler(400)
@app.errorhandler(500)
def plain_text_error(error):
    # The download script shows this text to the user instead of an HTML page.
    return error.description, error.code, {"Content-Type": "text/plain; charset=utf-8"}


@app.post("/download")
def download_deck():
    deck_name = request.form.get("deck_name", "").strip()

    if not deck_name:
        abort(400, "Deck name is required.")

    if len(deck_name) > MAX_DECK_NAME_CHARS:
        abort(400, "Deck name is too long.")

    hanzi_values = request.form.getlist("hanzi")
    pinyin_values = request.form.getlist("pinyin")
    english_values = request.form.getlist("english")

    if not (
        len(hanzi_values)
        == len(pinyin_values)
        == len(english_values)
    ):
        abort(400, "Invalid card data.")

    if len(hanzi_values) > MAX_CARDS:
        abort(400, "Too many cards.")

    cards = [
        PreparedCard(
            hanzi=hanzi.strip(),
            pinyin=pinyin.strip(),
            english=english.strip(),
        )
        for hanzi, pinyin, english in zip(
            hanzi_values,
            pinyin_values,
            english_values,
        )
        if hanzi.strip()
    ]

    if not cards:
        abort(400, "At least one card is required.")

    for card in cards:
        if not has_speakable_text(card.hanzi):
            abort(400, "A card has no text to pronounce.")

        if (
            len(card.hanzi) > MAX_TERM_CHARS
            or len(card.pinyin) > MAX_DETAIL_CHARS
            or len(card.english) > MAX_DETAIL_CHARS
        ):
            abort(400, "A card is too long.")

    temp_dir = tempfile.TemporaryDirectory()
    output_file = Path(temp_dir.name) / "deck.apkg"

    try:
        asyncio.run(
            build_deck(
                cards=cards,
                deck_name=deck_name,
                output_file=output_file,
            )
        )

        filename = secure_filename(deck_name.replace("::", "-"))
        if not filename:
            filename = "mandarin-deck"

        response = send_file(
            output_file,
            as_attachment=True,
            download_name=f"{filename}.apkg",
        )

        response.call_on_close(temp_dir.cleanup)
        return response

    except GeneratorError as exc:
        temp_dir.cleanup()
        abort(500, str(exc))
    except Exception:
        temp_dir.cleanup()
        app.logger.exception("Deck generation failed")
        abort(500, "Could not generate the deck.")


@app.get("/health")
def health():
    # Render calls this to check the service is running. Keep it cheap.
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(debug=True)