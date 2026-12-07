# Script data contract

`noorstream validate-script SCRIPT.json` accepts a JSON document with these fields:

```json
{
  "id": "unique-episode-id",
  "title": "বাংলা শিরোনাম",
  "disagreement_note": null,
  "sources": [
    {
      "id": "quran-ref-1",
      "kind": "quran",
      "title": "Verified translation or source title",
      "url": "https://reliable-source.example/reference",
      "locator": "Surah and ayah reference",
      "verified": true,
      "grading": null,
      "attribution": "Attribution/license where relevant"
    }
  ],
  "questions": [
    {
      "question": "বাংলায় একটি প্রশ্ন?",
      "answer": "সহজ বাংলায় উত্তর।",
      "claims": [
        {"text": "A discrete factual claim", "source_ids": ["quran-ref-1"]}
      ]
    }
  ]
}
```

There must be exactly five question/answer objects. The title, each question, and each answer must contain Bengali-script text. Every answer must include one or more factual claims; each claim must cite known source IDs and those source records must be marked verified. Quran/Hadith sources need an explicit locator; Hadith sources need a non-empty grading. Sources need a title and absolute HTTP(S) URL. These checks are structural safeguards only: the current validator does **not** fetch source pages, confirm verse numbering, authenticate hadith grading, assess translation quality, or decide scholarly disagreement. Only verified source records supplied by a qualified review/integration should pass.
