import unittest

from md2pukiwiki import convert_inline, convert_markdown


class EmphasisTests(unittest.TestCase):
    def test_bold_inside_italic(self):
        cases = [
            ("*斜体の中に **太字***", "'''斜体の中に &color(inherit){''太字''};'''"),
            ("***太字**の後も斜体*", "'''&color(inherit){''太字''};の後も斜体'''"),
            ("***太字かつ斜体***", "'''&color(inherit){''太字かつ斜体''};'''"),
            ("*前 **太字** 後*", "'''前 &color(inherit){''太字''}; 後'''"),
            (
                "*斜体の中に **`x`***",
                "'''斜体の中に &color(inherit){''&color(#000000,#F0F8FF){&#120;};''};'''",
            ),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(convert_inline(source), expected)

    def test_italic_inside_bold(self):
        self.assertEqual(convert_inline("**太字の中に *斜体***"), "''太字の中に '''斜体'''''")

    def test_redundant_emphasis(self):
        self.assertEqual(convert_inline("**前 __内側__ 後**"), "''前 内側 後''")
        self.assertEqual(convert_inline("*前 _内側_ 後*"), "'''前 内側 後'''")

    def test_bold_in_nested_heading(self):
        cases = [
            ("> # **重要**という見出し", ">\n~''重要という見出し''\n<"),
            ("> # 前の**強調**と**次**", ">\n~''前の強調と次''\n<"),
            ("> # *ここは **重要** です*", ">\n~'''''ここは 重要 です'''''\n<"),
            ("- # **重要**という見出し", "- &br;\n~''重要という見出し''"),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(convert_markdown(source), expected)

    def test_top_level_heading_keeps_selective_bold(self):
        self.assertEqual(convert_markdown("# **重要**という見出し"), "* ''重要''という見出し")

    def test_bold_next_to_japanese_punctuation(self):
        self.assertEqual(convert_markdown("これは**「重要」**です。"), "~これは''「重要」''です。")


if __name__ == "__main__":
    unittest.main()
