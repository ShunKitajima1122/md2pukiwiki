import unittest

from md2pukiwiki import convert_inline, convert_markdown


class LinkTests(unittest.TestCase):
    def test_link_followed_by_sentence(self):
        url = ("https://github.com/ShunKitajima1122/eea-vb/blob/"
               "c287ac2cacbb0b32e4ad00cec9ea6d0091baa34a/EPYC9175F-LATENCY-ja.md")
        name = "測定手順とプログラムの動作（c287ac2）"
        rest = "。時系列第2回と同じ順番で6方向を1巡し、予備各10試行、本測定各100試行を実施した"
        self.assertEqual(convert_markdown(f"  * [{name}]({url}){rest}"),
                         f"- [[{name}>{url}]]{rest}")

    def test_url_as_label_and_automatic_links(self):
        url = "https://example.org/path"
        for source in (url, f"<{url}>", f"[{url}]({url})", f"[]({url})"):
            with self.subTest(source=source):
                self.assertEqual(convert_inline(source), f"[[{url}]]")

    def test_bold_link_label_in_list(self):
        url = ("https://github.com/ShunKitajima1122/eea-vb/blob/"
               "50e50ec3f5e894dc819c1bce159f969e27444c84/EPYC9175F-SWEEP-ja.md")
        self.assertEqual(
            convert_markdown(f" * [**第2回の新判定（50e50ec）**]({url})"),
            f"- ''[[第2回の新判定（50e50ec）>{url}]]''",
        )

    def test_bold_link_inside_bold_and_plain_link(self):
        self.assertEqual(
            convert_inline("**前 [**A>B**](https://example.org/a) 後** [資料](https://example.org/b)"),
            "''前 [[A&#62;B>https://example.org/a]] 後'' [[資料>https://example.org/b]]",
        )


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


class QuotedListTests(unittest.TestCase):
    def test_lists_inside_quote_use_independent_levels(self):
        source = """- 卒論
    - 序論

        > 締め切り
        >
        > 1. 表紙
        > 2. 概要
        >
        > ---
        >
        > - 概要に含める点
        >     - 研究背景
        >
        > 提出期限
- ~~温度~~
"""
        self.assertEqual(
            convert_markdown(source),
            "\n".join([
                "- 卒論", "-- 序論", ">", "~締め切り", "+ 表紙", "+ 概要",
                "<", ">", "#hr", "- 概要に含める点", "-- 研究背景",
                "<", ">", "~提出期限", "<", "- %%温度%%",
            ]),
        )

    def test_four_consecutive_list_levels_report_source_line(self):
        source = "- 1\n  - 2\n    - 3\n      - 4"
        with self.assertRaisesRegex(ValueError, "リストは3階層まで[^\\n]*\\n4行目:       - 4$"):
            convert_markdown(source)


class ListImageTests(unittest.TestCase):
    def test_legacy_image_paragraph_stays_inside_list_item(self):
        caption = "図3　1.5 ↔ 2.3 GHz、背景1.5 GHz。ブロック中央値方式で採用した試行の分布。"
        source = f"- {caption}\n    \n    !cpu-fig5-split.png\n- 次の項目"
        self.assertEqual(
            convert_markdown(source),
            f"- {caption}\n#ref(./cpu-fig5-split.png,,50%)\n- 次の項目",
        )

    def test_image_after_nested_list_returns_to_parent_item(self):
        source = "1. 親\n   - 子\n\n   !plot.png\n\n   補足"
        self.assertEqual(
            convert_markdown(source),
            "+ 親\n-- 子\n+\n#ref(./plot.png,,50%)\n~補足",
        )

    def test_legacy_image_in_first_paragraph_stays_inline(self):
        self.assertEqual(
            convert_markdown("- [ ] !plot.png"),
            "- ☐ &ref(./plot.png,,50%);",
        )


class UnderlineTests(unittest.TestCase):
    def test_removes_tags_and_preserves_inner_formatting(self):
        self.assertEqual(
            convert_markdown('<U class="example">**強調**</U>と<u>本文</u>'),
            "~''強調''と本文",
        )

    def test_preserves_tag_in_code_and_escaped_text(self):
        self.assertEqual(convert_markdown("~~~html\n<u>例</u>\n~~~"), " <u>例</u>")
        self.assertEqual(convert_inline(r"\<u>例\</u>"), "&#60;u&#62;例&#60;/u&#62;")


class ConversionErrorTests(unittest.TestCase):
    def test_image_error_reports_table_row(self):
        source = "| 見出し |\n| --- |\n| ![例](a,b.png) |"
        with self.assertRaisesRegex(ValueError, r"3行目: \| !\[例\]\(a,b\.png\) \|$"):
            convert_markdown(source)


class ExportTests(unittest.TestCase):
    def test_escaped_export_with_quote_table_and_code(self):
        source = r"""* \[ ]  親
  * 子

>
        > <u>\*\*期限\*\*</u>
        > 1. \[資料](https://example.org/doc)

* \[x]  完了
  * 表

|項目|
|-|
|`a\_b`|

    * 手順

```c
            a\_b = \&x;
                f();
            ```

    * 次

      !\[図](plot\_1.png)

### 末尾"""
        self.assertEqual(convert_markdown(source), "\n".join([
            "- ☐ 親", "-- 子", ">", "~''期限''", "+ [[資料>https://example.org/doc]]", "<",
            "- ☑ 完了", "-- 表", "|CENTER:|c", "| 項目 |h",
            "| &color(#000000,#F0F8FF){&#97;&#95;&#98;}; |",
            "--- 手順", " a_b = &x;", "     f();",
            "--- 次&br;&br;&ref(./plot_1.png,,50%);", "", "*** 末尾",
        ]))

    def test_standard_fence_keeps_literal_escapes(self):
        source = "* \\[ ]  項目\n\n!\\[図](a.png)\n\n```\na\\_b\n```"
        self.assertTrue(convert_markdown(source).endswith("\n\n a\\_b"))

    def test_isolated_escape_is_literal(self):
        self.assertEqual(convert_markdown(r"* \[ ]  例"), "- &#91; &#93;  例")


class TaskListTests(unittest.TestCase):
    def test_task_states_in_nested_and_ordered_lists_inside_quote(self):
        source = "> 1. [x] **親**\n>    - [ ] 子\n>    - [X] 完了\n> 2. 通常の項目"
        self.assertEqual(
            convert_markdown(source),
            ">\n+ ☑ ''親''\n-- ☐ 子\n-- ☑ 完了\n+ 通常の項目\n<",
        )

    def test_task_marker_accepts_multiple_and_unicode_spaces(self):
        for separator in ("  ", "\t", "\u00a0", "\u3000", " \u3000"):
            with self.subTest(separator=separator):
                self.assertEqual(
                    convert_markdown(f"- [ ]{separator}テストテキスト"),
                    "- ☐ テストテキスト",
                )

    def test_only_literal_markers_at_the_start_of_items_are_tasks(self):
        cases = [
            ("[ ] 段落", "~&#91; &#93; 段落"),
            (r"- \[x] 文字", "- &#91;x&#93; 文字"),
            ("- [x]文字", "- &#91;x&#93;文字"),
            ("- 親\n\n  [x] 続きの段落", "- 親&br;&br;&#91;x&#93; 続きの段落"),
            ("- [ ]", "- ☐"),
            ("- [x] 作業\n\n[x]: https://example.com/", "- ☑ 作業"),
        ]
        for source, expected in cases:
            with self.subTest(source=source):
                self.assertEqual(convert_markdown(source), expected)


if __name__ == "__main__":
    unittest.main()
