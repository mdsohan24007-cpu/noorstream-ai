import unittest

from noorstream.research import (Claim, QuestionAnswer, ResearchError, Script, Source,
                                SourceKind, validate_script)


def valid_script():
    source = Source("quran-1", SourceKind.QURAN, "কুরআন", "https://example.org/quran", "সূরা ১:১", True)
    qa = QuestionAnswer("প্রশ্ন কী?", "উত্তর এখানে।", (Claim("একটি যাচাইকৃত দাবি", ("quran-1",)),))
    return Script("test-1", "ইসলামি জ্ঞান", (qa,) * 5, (source,))


class ResearchTests(unittest.TestCase):
    def test_accepts_exactly_five_bengali_source_backed_qas(self):
        validate_script(valid_script())

    def test_rejects_wrong_question_count(self):
        script = valid_script()
        with self.assertRaisesRegex(ResearchError, "exactly five"):
            validate_script(Script(script.id, script.title, script.questions[:4], script.sources))

    def test_rejects_incomplete_question_or_answer(self):
        script = valid_script()
        original = script.questions[0]
        qas = list(script.questions)
        qas[0] = QuestionAnswer("একটি অসম্পূর্ণ প্রশ্ন", original.answer, original.claims)
        with self.assertRaisesRegex(ResearchError, "complete question"):
            validate_script(Script(script.id, script.title, tuple(qas), script.sources))
        qas[0] = QuestionAnswer(original.question, "অসম্পূর্ণ উত্তর", original.claims)
        with self.assertRaisesRegex(ResearchError, "complete sentence"):
            validate_script(Script(script.id, script.title, tuple(qas), script.sources))

    def test_rejects_unverified_source(self):
        script = valid_script()
        source = Source("quran-1", SourceKind.QURAN, "কুরআন", "https://example.org/quran", "সূরা ১:১", False)
        with self.assertRaisesRegex(ResearchError, "unverified"):
            validate_script(Script(script.id, script.title, script.questions, (source,)))

    def test_rejects_hadith_without_grading(self):
        source = Source("hadith-1", SourceKind.HADITH, "হাদিস", "https://example.org/h", "বুখারি ১", True)
        qa = QuestionAnswer("প্রশ্ন?", "উত্তর।", (Claim("দাবি", ("hadith-1",)),))
        with self.assertRaisesRegex(ResearchError, "authenticity grading"):
            validate_script(Script("h", "হাদিস", (qa,) * 5, (source,)))

    def test_rejects_uncited_claim(self):
        script = valid_script()
        qa = QuestionAnswer("প্রশ্ন?", "উত্তর।", (Claim("দাবি", ()),))
        with self.assertRaisesRegex(ResearchError, "uncited"):
            validate_script(Script(script.id, script.title, (qa,) * 5, script.sources))

    def test_rejects_unknown_reference(self):
        script = valid_script()
        qa = QuestionAnswer("প্রশ্ন?", "উত্তর।", (Claim("দাবি", ("missing",)),))
        with self.assertRaisesRegex(ResearchError, "unknown source"):
            validate_script(Script(script.id, script.title, (qa,) * 5, script.sources))


if __name__ == "__main__":
    unittest.main()
