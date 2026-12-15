import re
import sys
from pathlib import Path
from urllib.parse import quote

from markdown_it import MarkdownIt
from markdown_it.common.utils import isMdAsciiPunct, isPunctChar
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline.emphasis import tokenize as tokenize_emphasis
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.tree import SyntaxTreeNode


JAPANESE_TEXT = re.compile(
    r"[ぁ-ゖァ-ヺー々〆〇㐀-䶿一-鿿\U00020000-\U000323AF]"
)


def tokenize_japanese_bold(state: StateInline, silent: bool) -> bool:
    start = state.pos
    if not tokenize_emphasis(state, silent):
        return False
    if state.src[start] != "*" or state.pos - start != 2:
        return True
    if start == 0 or state.pos == state.posMax:
        return True

    before = state.src[start - 1]
    after = state.src[state.pos]
    # 「説明**（重要）**です」のように、記号と日本語の間でも太字を認める。
    can_open = JAPANESE_TEXT.fullmatch(before) is not None and (
        isMdAsciiPunct(ord(after)) or isPunctChar(after)
    )
    can_close = JAPANESE_TEXT.fullmatch(after) is not None and (
        isMdAsciiPunct(ord(before)) or isPunctChar(before)
    )
    for delimiter in state.delimiters[-2:]:
        delimiter.open = delimiter.open or can_open
        delimiter.close = delimiter.close or can_close
    return True


TASK_MARKER = re.compile(r"^\[([ xX])\](?:\s+|$)")


def recognize_task_items(state: StateCore) -> None:
    # 参照リンクとして解釈される前に、リスト項目の先頭段落でだけ判定する。
    tokens = state.tokens
    for item, paragraph, inline in zip(tokens, tokens[1:], tokens[2:]):
        if (item.type, paragraph.type, inline.type) != (
            "list_item_open", "paragraph_open", "inline"
        ):
            continue
        match = TASK_MARKER.match(inline.content)
        if match:
            inline.meta["task_marker"] = "☐" if match[1] == " " else "☑"
            inline.content = inline.content[match.end():]


BR = "&br;"
MD = (
    MarkdownIt("commonmark", {"html": True, "linkify": True})
    .enable(["table", "strikethrough", "linkify"])
    .disable("html_block")
)
MD.inline.ruler.at("emphasis", tokenize_japanese_bold)
MD.core.ruler.before("inline", "task_items", recognize_task_items)
HTML_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
HTML_UNDERLINE = re.compile(r"</?u(?=[\s/>])", re.IGNORECASE)
LIST_TYPES = ("bullet_list", "ordered_list")
LEGACY_IMAGE = re.compile(r"!([^\n]+\.(?:png|jpe?g|gif|webp|svg))", re.IGNORECASE)


class ConversionError(ValueError):
    def __init__(self, message: str, line_map: list[int] | None):
        super().__init__(message)
        self.line_map = line_map


def escape_text(text: str) -> str:
    """Markdownで文字として扱われた記号を、Wiki記法として再解釈させない。"""
    return re.sub(r"[&<>\[\]{}|'~%()]", lambda m: f"&#{ord(m[0])};", text)


def plain_text(text: str) -> str:
    # 入力済みの &br; は維持する。コード内にはこの処理を適用しない。
    return BR.join(escape_text(part) for part in re.split(r"&br;", text, flags=re.I))


def wiki_url(url: str) -> str:
    return quote(url, safe=":/?#@!$&'()*+,;=%~_-")


def image_ref(source: str, *, block: bool = False) -> str:
    if not re.match(r"(?:[a-z][a-z0-9+.-]*:|[./])", source, re.I):
        source = "./" + source
    # ref の引数区切りと衝突する文字を検出する。
    if any(char in source for char in ",()\r\n|"):
        raise ValueError("画像名・画像URLに , ( ) | または改行が含まれています。")
    return f"#ref({source},,50%)" if block else f"&ref({source},,50%);"


def is_underline_tag(token) -> bool:
    return token.type == "html_inline" and HTML_UNDERLINE.match(token.content) is not None


def render_inline(tokens, *, bold: bool = False) -> str:
    tokens = [token for token in tokens if not is_underline_tag(token)]
    output = ["''"] if bold else []
    index = 0
    emphasis_depth = {"strong": int(bold), "em": 0}

    def explicit_break(token, *, at_end: bool) -> bool:
        return (
            token.type == "html_inline" and HTML_BR.fullmatch(token.content) is not None
        ) or (token.type == "text" and (
            token.content.lower().endswith("&br;") if at_end
            else token.content.lower().startswith("&br;")
        ))

    while index < len(tokens):
        token = tokens[index]
        kind = token.type
        if kind == "text":
            image = LEGACY_IMAGE.fullmatch(token.content.strip())
            output.append(image_ref(image[1]) if image else plain_text(token.content))
        elif kind in ("softbreak", "hardbreak"):
            # 明示した改行に隣接する物理改行を二重に数えない。
            adjacent = (index > 0 and explicit_break(tokens[index - 1], at_end=True)) or (
                index + 1 < len(tokens) and explicit_break(tokens[index + 1], at_end=False)
            )
            if kind != "softbreak" or not adjacent:
                output.append(BR)
        elif kind in ("strong_open", "strong_close", "em_open", "em_close"):
            mark = token.tag
            opening = token.nesting == 1
            if not opening:
                emphasis_depth[mark] -= 1
            if emphasis_depth[mark] == 0:
                if mark == "em":
                    output.append("'''")
                elif emphasis_depth["em"]:
                    # PukiWiki は斜体を先に処理する。内側の太字を別に解析させる。
                    output.append("&color(inherit){''" if opening else "''};")
                else:
                    output.append("''")
            if opening:
                emphasis_depth[mark] += 1
        elif kind in ("s_open", "s_close"):
            output.append("%%")
        elif kind == "code_inline":
            # 自動リンクやWiki記法も無効化し、コードを文字として表示する。
            code = "".join(f"&#{ord(char)};" for char in token.content)
            output.append(f"&color(#000000,#F0F8FF){{{code}}};")
        elif kind == "html_inline":
            output.append(BR if HTML_BR.fullmatch(token.content) else escape_text(token.content))
        elif kind == "link_open":
            url = wiki_url(token.attrGet("href") or "")
            start = index + 1
            while index < len(tokens) and tokens[index].type != "link_close":
                index += 1
            label = tokens[start:index]
            # MarkdownIt は strong の前後に空の text を挿入することがある。
            label = [t for t in label if t.type != "text" or t.content]
            kinds = [t.type for t in label]
            bold_label = kinds == ["strong_open", "text", "strong_close"]
            if (url.startswith(("https://", "http://"))
                    and not token.markup and (bold_label or kinds == ["text"])):
                name = label[1 if bold_label else 0].content
                link = f"[[{escape_text(name)}>{url}]]" if name != url else f"[[{url}]]"
                if not bold_label or emphasis_depth["strong"]:
                    output.append(link)
                elif emphasis_depth["em"]:
                    output.append(f"&color(inherit){{''{link}''}};")
                else:
                    output.append(f"''{link}''")
            else:
                output.append(f"[[{url}]]")
        elif kind == "image":
            output.append(image_ref(token.attrGet("src") or ""))
        else:
            raise ValueError(f"未対応のインライン要素: {kind}")
        index += 1
    if bold:
        output.append("''")
    return "".join(output)


def convert_inline(text: str) -> str:
    """元コードと同じく、文字列を受け取るインライン変換関数。"""
    return render_inline(MD.parseInline(text)[0].children or [])


def inline_node(node: SyntaxTreeNode, *, bold: bool = False) -> str:
    output = []
    for child in node.children:
        if child.type != "inline":
            continue
        try:
            output.append(render_inline(child.token.children or [], bold=bold))
        except ValueError as error:
            raise ConversionError(str(error), child.map) from error
    return "".join(output)


def paragraph(node: SyntaxTreeNode, *, block_image: bool = False) -> str:
    if len(node.children) == 1 and node.children[0].type == "inline":
        inline = node.children[0]
        # 元プログラムの独自画像記法 !filename.png も維持する。
        match = LEGACY_IMAGE.fullmatch(inline.content.strip())
        if match and not any(is_underline_tag(token) for token in inline.token.children or []):
            try:
                value = image_ref(match[1], block=block_image)
            except ValueError as error:
                raise ConversionError(str(error), inline.map) from error
        else:
            value = inline_node(node)
        task_marker = inline.token.meta.get("task_marker")
        if task_marker:
            return f"{task_marker} {value}" if value else task_marker
        return value
    return inline_node(node)


def convert_table(node: SyntaxTreeNode) -> list[str]:
    rows = [row for section in node.children for row in section.children]
    if not rows:
        return []
    styles = []
    for cell in rows[0].children:
        style = cell.attrGet("style") or ""
        align = "RIGHT" if "right" in style else "LEFT" if "left" in style else "CENTER"
        styles.append(align + ":")
    output = ["|" + "|".join(styles) + "|c"]
    for row in rows:
        cells = [inline_node(cell) for cell in row.children]
        # 先頭の空白で、セル内容の # や ~ がWikiの制御記号になるのを防ぐ。
        line = "| " + " | ".join(cells) + " |"
        if row.children and row.children[0].type == "th":
            line += "h"
        output.append(line)
    return output


def code_lines(content: str) -> list[str]:
    # splitlines()だとコード中の一部の制御文字も改行として扱うため、\nだけで分割する。
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # パーサーが付ける末尾改行のみ除く。
    return [" " + line for line in lines] or [" "]


def render_list(node: SyntaxTreeNode, depth: int, quote_depth: int) -> list[str]:
    level = depth + 1
    if level > 3:
        raise ConversionError(
            "PukiWiki標準のリストは3階層までです。入力の階層を減らしてください。",
            [node.map[0], node.map[0] + 1],
        )
    marker = ("+" if node.type == "ordered_list" else "-") * level
    output = []
    for item in node.children:
        # 空項目も、親への復帰記号と区別できるよう内容を与える。
        output.append(marker + " " + BR)
        previous = None
        for child in item.children:
            if child.type == "paragraph":
                value = paragraph(child, block_image=previous is not None)
                if value.startswith("#ref("):
                    if previous in LIST_TYPES:
                        output.append(marker)
                    # ブロックプラグインを親項目内の独立した行として出力する。
                    output.append(value)
                    previous = "image"
                    continue
                if previous is None:
                    output[-1] = marker + " " + (value or BR)
                elif previous == "paragraph":
                    output[-1] += BR + BR + value
                else:
                    if previous in LIST_TYPES:
                        output.append(marker)  # 新しい項目を作らず親項目に戻る。
                    output.append("~" + value)
            else:
                if previous in LIST_TYPES:
                    output.append(marker)
                output.extend(render_block(child, level, quote_depth))
            previous = child.type
    return output


def render_block(node: SyntaxTreeNode, depth: int = 0, quote_depth: int = 0) -> list[str]:
    kind = node.type
    if kind == "paragraph":
        value = paragraph(node, block_image=depth == 0)
        # 通常の文章が |、#、// などで始まっても別のブロックにしない。
        return [value if value.startswith("#ref(") else "~" + value]
    if kind in LIST_TYPES:
        return render_list(node, depth, quote_depth)
    if kind in ("fence", "code_block"):
        return code_lines(node.content)
    if kind == "table":
        return convert_table(node)
    if kind == "heading":
        if depth or quote_depth:
            # 見出しでコンテナーから脱出しないよう、内部では強調表示にする。
            return ["~" + inline_node(node, bold=True)]
        level = min(int(node.tag[1:]), 3)
        return ["*" * level + " " + inline_node(node)]
    if kind == "hr":
        return ["#hr" if depth or quote_depth else "----"]
    if kind == "blockquote":
        level = quote_depth + 1
        if level > 3:
            raise ConversionError(
                "PukiWiki標準の引用は3階層までです。",
                [node.map[0], node.map[0] + 1],
            )
        opening = ">" * level
        closing = "<" * level
        output = [opening]
        previous = None
        for child in node.children:
            if previous in LIST_TYPES:
                # リスト直後のブロックは最後の項目に入るため、引用を開き直す。
                output.extend([closing, opening])
            # 引用の中では外側のリストとは独立にリスト階層を数える。
            output.extend(render_block(child, quote_depth=level))
            previous = child.type
        output.append(closing)
        return output
    raise ConversionError(f"未対応のブロック要素: {kind}", node.map)


def restore_export_inline(line: str) -> str:
    line = re.sub(r"\\\[(?=[ xX]\]  |[^\]\n]*\]\()", "[", line)
    line = line.replace(r"\*\*", "**")
    # 通常の本文の \_ 等は Markdown パーサーが処理する。
    return re.sub(r"`[^`]+`", lambda m: unescape_export_code(m[0]), line)


def unescape_export_code(code: str) -> str:
    return re.sub(r"\\([_*&~])", r"\1", code)


def normalize_export(text: str) -> str:
    """貼り付け時に再エスケープされたNotion出力を、行番号を保って復元する。"""
    # 意図的な単独のエスケープと区別するため複数の特徴を確認する。
    task = re.search(r"(?m)^ *(?:[*+-]|\d+\.) +\\\[[ xX]\]  ", text)
    image = re.search(r"(?m)^ *!\\\[[^\n]*?\]\(", text)
    escaped = r"\*\*" in text or r"\_" in text
    if not ((task and image) or ((task or image) and escaped)):
        return text

    lines = text.split("\n")
    indent = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#"):
            indent = ""
        item = re.match(r" *(?:[*+-]|\d+\.) +", line)
        if item:
            indent = " " * item.end()

        # リスト内の表は先頭の空白が全行失われる。
        if indent and line.startswith("|"):
            while i < len(lines) and lines[i].startswith("|"):
                lines[i] = indent + restore_export_inline(lines[i])
                i += 1
            continue

        # 引用とフェンスでは開始行だけが左端、残りは元の字下げになる。
        if line.rstrip() == ">" and i + 1 < len(lines):
            prefix = re.match(r"( +)>", lines[i + 1])
            if prefix:
                lines[i] = indent + line
                i += 1
                while i < len(lines) and lines[i].startswith(prefix[0]):
                    lines[i] = indent + restore_export_inline(lines[i].lstrip())
                    i += 1
                continue
        if line.startswith("```"):
            end = i + 1
            while end < len(lines) and lines[end].strip() != "```":
                end += 1
            if end == len(lines):
                break
            width = len(lines[end]) - len(lines[end].lstrip())
            if width >= 4:
                lines[i] = indent + line
                for j in range(i + 1, end + 1):
                    body = lines[j].removeprefix(" " * width)
                    lines[j] = indent + unescape_export_code(body)
            i = end + 1
            continue
        lines[i] = restore_export_inline(line)
        i += 1
    return "\n".join(lines)


def convert_markdown(text: str) -> str:
    # BOMとWindows/Macの改行を正規化する。コード中の空白は削らない。
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    tree = SyntaxTreeNode(MD.parse(normalize_export(text)))
    try:
        blocks = ["\n".join(render_block(node)) for node in tree.children]
    except ConversionError as error:
        if error.line_map is None:
            raise
        start, end = error.line_map
        lines = text.split("\n")
        excerpt = "\n".join(f"{index + 1}行目: {lines[index]}" for index in range(start, end))
        raise ValueError(f"{error}\n{excerpt}") from error
    # 空行はトップレベルのブロック間だけに出力する。
    return "\n\n".join(blocks)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Notion/MarkdownをPukiWiki形式へ変換")
    parser.add_argument("input", nargs="?", help="UTF-8入力ファイル。省略時は標準入力")
    parser.add_argument("-o", "--output", help="UTF-8出力ファイル。省略時は標準出力")
    args = parser.parse_args()
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        text = Path(args.input).read_text(encoding="utf-8-sig") if args.input else sys.stdin.read()
        result = convert_markdown(text)
        if args.output:
            Path(args.output).write_text(result + ("\n" if result else ""), encoding="utf-8")
        else:
            print(result, end="\n" if result else "")
    except (OSError, ValueError) as error:
        parser.exit(1, f"変換エラー: {error}\n")


if __name__ == "__main__":
    main()
