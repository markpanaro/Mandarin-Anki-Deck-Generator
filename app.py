from pathlib import Path

from flask import Flask, render_template, request

from generator import normalize_terms, prepare_cards


app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
CEDICT_FILE = BASE_DIR / "cedict_1_0_ts_utf-8_mdbg.txt"


@app.route("/", methods=["GET", "POST"])
def index():
    raw_terms = ""
    deck_name = "Mandarin-Dev::Web Preview"
    translate_missing = True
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
                cards = prepare_cards(
                    terms=terms,
                    cedict_file=CEDICT_FILE,
                    translate_missing=translate_missing,
                )
            except Exception:
                app.logger.exception("Card preparation failed")
                error = "Could not prepare cards. Check the terminal for details."

    return render_template(
        "index.html",
        raw_terms=raw_terms,
        deck_name=deck_name,
        translate_missing=translate_missing,
        cards=cards,
        error=error,
    )


if __name__ == "__main__":
    app.run(debug=True)