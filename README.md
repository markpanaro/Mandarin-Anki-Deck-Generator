# Mandarin Anki Generator

A simple command-line tool for turning Mandarin vocabulary lists into Anki flashcard decks.

Given a plain text file with one Mandarin word, phrase, or sentence per line, this tool generates an Anki `.apkg` deck with:

- Mandarin on the front
- Pinyin on the back
- English definition or translation on the back
- Mandarin audio pronunciation on the back

This is intended for language learners who want to quickly turn vocabulary or saved phrases into Anki cards. I built it because I often learned new Mandarin words I wanted to review, but did not always have time to manually create cards, look up definitions, add pinyin, and attach audio.

The script works best with vocabulary words and common phrases that can be found in CC-CEDICT. For longer or more colloquial phrases, pronunciation should still be generated correctly, but the English translation may be imperfect.

Generated `.apkg` decks can be imported directly into Anki Desktop.

## Basic Usage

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