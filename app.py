import asyncio
import tempfile
from pathlib import Path

from flask import Flask, abort, render_template, request, send_file
from werkzeug.utils import secure_filename

from generator import (
    GeneratorError,
    PreparedCard,
    build_deck,
    normalize_terms,
    prepare_cards,
)


app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
CEDICT_FILE = BASE_DIR / "cedict_1_0_ts_utf-8_mdbg.txt"


@app.route("/", methods=["GET", "POST"])
def index():
    raw_terms = ""
    deck_name = "Mandarin-Dev::Web Preview"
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
                error = "Could not prepare cards. Check the terminal for details."

    return render_template(
        "index.html",
        raw_terms=raw_terms,
        deck_name=deck_name,
        translate_missing=translate_missing,
        cards=cards,
        lara_count=lara_count,
        error=error,
    )


@app.post("/download")
def download_deck():
    deck_name = request.form.get("deck_name", "").strip()

    if not deck_name:
        abort(400, "Deck name is required.")

    hanzi_values = request.form.getlist("hanzi")
    pinyin_values = request.form.getlist("pinyin")
    english_values = request.form.getlist("english")

    if not (
        len(hanzi_values)
        == len(pinyin_values)
        == len(english_values)
    ):
        abort(400, "Invalid card data.")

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


if __name__ == "__main__":
    app.run(debug=True)