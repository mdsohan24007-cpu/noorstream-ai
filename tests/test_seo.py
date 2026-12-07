import unittest

from noorstream.seo import BengaliMetadata, MetadataError, build_metadata, validate_metadata


class SeoTests(unittest.TestCase):
    def test_valid_deterministic_metadata(self):
        value = BengaliMetadata("ইসলামি শিক্ষা", "সূত্রভিত্তিক পরিচিতি।", ("ইসলাম", "শিক্ষা"))
        self.assertEqual(validate_metadata(value), value)

    def test_rejects_empty_and_non_bengali_fields(self):
        for value in (BengaliMetadata("", "বর্ণনা", ("ট্যাগ",)),
                      BengaliMetadata("English", "বর্ণনা", ("ট্যাগ",)),
                      BengaliMetadata("শিরোনাম", "", ("ট্যাগ",)),
                      BengaliMetadata("শিরোনাম", "বর্ণনা", ("",))):
            with self.subTest(value=value), self.assertRaises(MetadataError):
                validate_metadata(value)

    def test_enforces_lengths_and_tag_count(self):
        with self.assertRaisesRegex(MetadataError, "exceeds"):
            validate_metadata(BengaliMetadata("শিরোনাম", "বর্ণনা", ("ট্যাগ",)), title_max=2)
        with self.assertRaisesRegex(MetadataError, "at most"):
            validate_metadata(BengaliMetadata("শিরোনাম", "বর্ণনা", ("এক", "দুই")), tag_max=1)

    def test_generator_receives_only_supplied_facts_prompt_and_output_validated(self):
        prompts = []
        result = build_metadata("শিরোনাম", "প্রস্তাব", ["ট্যাগ"],
                                source_facts=["প্রদত্ত তথ্য"],
                                generator=lambda prompt: prompts.append(prompt) or "তথ্যনির্ভর বিবরণ")
        self.assertEqual(result.description, "তথ্যনির্ভর বিবরণ")
        self.assertIn("প্রদত্ত তথ্য", prompts[0])
        with self.assertRaises(MetadataError):
            build_metadata("শিরোনাম", "বিবরণ", ["ট্যাগ"], generator=lambda _: "নতুন তথ্য")


if __name__ == "__main__":
    unittest.main()
