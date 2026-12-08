# Script data contract

`noorstream validate-script SCRIPT.json` accepts a JSON document with the following fields:

```json
{
  "id": "unique-episode-id",
  "title": "বাংলা শিরোনাম",
  "hook": "বাংলা সূচনা",
  "intro": "বাংলা পরিচিতি",
  "conclusion": "বাংলা উপসংহার",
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
        {"text": "একটি যাচাইযোগ্য দাবির বাংলা সারাংশ", "source_ids": ["quran-ref-1"]}
      ]
    }
  ]
}
```

There must be exactly five question/answer objects. The title, every question and every answer must contain Bengali-script text. Each answer needs one or more factual claims, and every claim must cite known source IDs marked verified. Quran/Hadith sources need a locator; Hadith sources need a returned grading. Each source needs a title and absolute HTTP(S) URL.

These structural checks do not fetch source pages, confirm the truth of a paraphrase, assess translation quality or resolve scholarly disagreement. Quran Foundation retrieval matches the requested verse key and configured translation record; Sunnah retrieval retains source-returned grading labels. Neither API lookup establishes that a generated answer is a correct religious interpretation. Generated drafts remain held for scholarly review. Approval requires the reviewer ID to match protected `APPROVED_SCHOLAR_IDS`, but this package does not authenticate that identity; establish reviewer identity outside this package before relying on approval.
