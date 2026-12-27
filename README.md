# Mandarin Anki Generator

A small tool for turning Mandarin vocabulary lists into Anki flashcard decks. It runs as a web app or from the command line, and is aimed at Traditional characters and Taiwan Mandarin.

Given a list with one Mandarin word, phrase, or sentence per line, this tool generates an Anki `.apkg` deck with:

- Mandarin on the front
- Pinyin on the back
- English definition or translation on the back
- Mandarin audio pronunciation on the back

This is intended for language learners who want to quickly turn vocabulary or saved phrases into Anki cards. I built it because I often learned new Mandarin words I wanted to review, but did not always have time to manually create cards, look up definitions, add pinyin, and attach audio.

The tool works best with vocabulary words and common phrases that can be found in CC-CEDICT. For longer or more colloquial phrases, pinyin and audio are still generated, but the English translation may be imperfect.

Generated `.apkg` decks can be imported directly into Anki Desktop.

## Web app

1. Enter a deck name and paste Mandarin items, one per line.
2. Tick the Lara option if you want phrases and sentences that are not in CC-CEDICT translated automatically.
3. Click **Prepare cards**. The pinyin and English appear in a table.
4. Edit any field, or remove cards you do not want.
5. Click **Download Anki deck** and import the `.apkg` file into Anki.

## How it works

For each item:

1. The English definition comes from CC-CEDICT (the first two definitions of the entry).
2. If the item is not in CC-CEDICT and the Lara option is ticked, it is translated with Lara Translate (`zh-TW` to `en-US`) and the review page tells you how many cards used Lara.
3. Pinyin is generated with pypinyin, using phrase readings from CC-CEDICT where they are clear.
4. Audio is generated with the `zh-TW-HsiaoChenNeural` voice.

You review and edit the cards before the deck is built. The deck is built from the reviewed cards, so your edits are kept and nothing is translated twice.

## Design decisions

**Definitions come from CC-CEDICT.** For single words and common phrases, a real dictionary is usually better than machine translation, and it is free and instant. Cards use the first two definitions, which are usually the common ones, and I kept CC-CEDICT's classifier notes (like `CL:所[suo3]` on 學校) because they are useful to a learner. Surname and variant-of entries are skipped when a better definition exists.

**Anything CC-CEDICT does not have goes to Lara.** Full sentences and slang may not be in a dictionary, so those go to Lara Translate (`zh-TW` to `en-US`). I started with Argos, which was weak on colloquial sentences, and tested DeepL, which was slightly more idiomatic on longer sentences. I went with Lara because its free API allowance resets every month, and its Fluid style came close enough to DeepL (Faithful was noticeably stiffer). Any translation can be edited before the deck is built.

**Pinyin adjusted for Taiwan pronunciation.** pypinyin's phrase data is keyed on Simplified, so Traditional words like 銀行 were read one character at a time (yín xíng). The app loads CC-CEDICT's phrase readings into pypinyin, including its Taiwan pronunciation notes, which fixes the common cases. The trade-off is that words CC-CEDICT does not annotate (研究, 企業) can still show a Mainland reading. pypinyin-dict did not help, because its data is Simplified-keyed too.

**It is sized for a free host.** Render's free tier has 512 MB of memory and sleeps when idle, so the limits are deliberate: 100 cards per deck, 100 characters per item (lowered from 200 after timing tests), and a cap on request size. Audio is generated one card at a time, about 4 seconds per long sentence, so a full deck of long lines takes several minutes. Nothing is stored. Each deck is built in a temporary folder and deleted, and the Lara credentials stay on the server.

## Running locally

Create a virtual environment and install the dependencies (developed on Python 3.13):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

The Lara option is optional. To use it, create a file named `.env` in the project folder (it is ignored by Git):

```text
LARA_ACCESS_KEY_ID=your-access-key-id
LARA_ACCESS_KEY_SECRET=your-access-key-secret
```

Start the app and open <http://127.0.0.1:5000>:

```powershell
python app.py
```

## Command-line usage

Create a `vocab.txt` file with one item per line:

```text
你好
謝謝
學校
我想喝水。
你今天忙嗎？
```

Run:

```powershell
python simple_mandarin_anki.py `
  --input vocab.txt `
  --cedict .\cedict_1_0_ts_utf-8_mdbg.txt `
  --deck "Mandarin::Lesson 1" `
  --output out/mandarin_lesson_1.apkg `
  --translate-missing
```

Then import the generated `.apkg` file into Anki Desktop:

```text
out/mandarin_lesson_1.apkg
```

`--translate-missing` uses Lara and needs the `.env` file described above. Leave it out to use CC-CEDICT only.

## Hosting on Render

The app runs on a Render web service. Settings:

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt` |
| Start command | `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120` |
| Health check path | `/health` |
| Environment variables | `LARA_ACCESS_KEY_ID`, `LARA_ACCESS_KEY_SECRET` |

The Python version comes from `.python-version`. Set the Lara keys as Render environment variables, not in a `.env` file.

The threads let `/health` answer while a long deck is being built. On Render's free tier the service sleeps after 15 minutes without traffic. The first page load afterwards takes about a minute, and the first time preparing cards after that takes about half a minute while the dictionary loads.

## Known limitations

- **Pinyin may not match Taiwan readings.** Pinyin comes from pypinyin, whose data follows Mainland readings. CC-CEDICT phrase readings fix many Traditional words, but some words will still show a Mainland reading, even though the audio uses a Taiwan voice.
- **Machine translations can be wrong.** Dictionary definitions are shown as written in CC-CEDICT, including notes such as classifiers. Lara translations are machine output and can be wrong. Check them before generating the deck.
- **The Lara free plan is small.** When the monthly allowance is used up, translations pause until it resets. Untick the Lara option to keep using the dictionary.
- **The audio service is unofficial.** Audio uses the edge-tts library, which talks to Microsoft's online voice service rather than a licensed API. It could change or stop working.
- **Long decks take time.** Audio is generated one card at a time, so a deck of long sentences can take several minutes.

## Credits

- Dictionary data: [CC-CEDICT](https://www.mdbg.net/chinese/dictionary?page=cc-cedict), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). See [ThirdPartyNotices.md](ThirdPartyNotices.md).
- Translation: [Lara Translate](https://laratranslate.com).