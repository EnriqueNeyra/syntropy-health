"""
Clinical documents as readable text, with the shape they had: paragraphs, headings, lists and tables.

Sources send a note as HTML, as a C-CDA document (HL7's XML, what US systems exchange visit summaries in), as RTF or as plain text.
Whatever it came as, what's kept is plain text in one simple form, which the app draws, and search, Ask and exports read as it is:

* a blank line between paragraphs, and a new line where the source started one
* ``## `` before a heading
* ``• `` before a list item (``1. `` in a numbered list), two spaces further in for a list inside a list, or for an item's next line
* a table's rows as lines, with a tab between cells

Markup is read the way a browser would: line breaks and indentation in the file itself mean nothing outside ``<pre>``.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any, Iterable, Optional, Union
from xml.etree.ElementTree import Element

READER = 2          # goes up when documents are read better, so a sync fetches and reads again what an earlier one read
MAX_DEPTH = 120
HEADING = "## "
BULLET = "• "
_MAX_HEADING = 80
_LAYOUT_CELL = 400  # a "cell" with this much in it is a page laid out with a table, not a value in one

_BLOCKS = {"p", "div", "section", "article", "header", "footer", "main", "aside", "address", "blockquote", "pre", "dl", "dt", "dd", "figure",
           "figcaption", "fieldset", "form", "hr", "body", "html", "center", "paragraph", "caption", "footnote", "text"}
_SPACED = {"p", "paragraph", "blockquote", "hr", "dl", "footnote"}      # set apart from what's around them, as a browser does
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_SKIPPED = {"head", "script", "style", "title", "template", "noscript", "object", "svg"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "embed", "source", "track", "wbr"}
_BOLD = re.compile(r"font-weight\s*:\s*(bold|[6-9]00)", re.I)
_HIDDEN = re.compile(r"display\s*:\s*none", re.I)
_TIGHT = re.compile(r"margin(?:-top)?\s*:\s*0", re.I)
_SPACE = re.compile(r"[ \t\r\n\f\v]+")
_MARKER = re.compile(r"^(?:[•·▪◦‣●○■□*\-–]|\(?\d{1,2}[.)]|o)$")
_INVISIBLE = re.compile("[​‌‍⁠﻿­]")


class _Node:
    __slots__ = ("tag", "attrs", "children")

    def __init__(self, tag: str, attrs: Optional[dict[str, str]] = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[Union[str, "_Node"]] = []


class _Tree(HTMLParser):
    """HTML as a tree, forgiving what browsers forgive: tags never closed, or closed out of order."""
    # What opening one of these ends, where the source left out the closing tag.
    ENDS = {"li": ({"li"}, {"ul", "ol"}), "tr": ({"tr", "td", "th"}, {"table"}), "td": ({"td", "th"}, {"tr", "table"}),
            "th": ({"td", "th"}, {"tr", "table"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"})}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("body")
        self.stack = [self.root]

    def _close(self, tags: set[str], within: set[str]) -> None:
        for at in range(len(self.stack) - 1, 0, -1):
            if self.stack[at].tag in within:
                return
            if self.stack[at].tag in tags:
                del self.stack[at:]
                if tags != {"tr", "td", "th"}:
                    return
                self._close(tags, within)
                return

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.ENDS:
            self._close(*self.ENDS[tag])
        elif (tag in _BLOCKS or tag in _HEADINGS or tag in ("ul", "ol", "table")) and self.stack[-1].tag == "p":
            self.stack.pop()
        node = _Node(tag, {k: v or "" for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag not in _VOID and len(self.stack) < MAX_DEPTH:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        self.stack[-1].children.append(_Node(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag: str) -> None:
        for at in range(len(self.stack) - 1, 0, -1):
            if self.stack[at].tag == tag:
                del self.stack[at:]
                return
            if self.stack[at].tag in ("td", "th", "table") and tag not in ("tr", "table", "tbody", "thead", "tfoot"):
                return      # a stray closing tag inside a cell doesn't end the table around it

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


def _from_xml(el: Element, depth: int = 0) -> _Node:
    """A C-CDA section's narrative, in the same tree. Its few tags have their own names for what HTML has."""
    names = {"paragraph": "p", "item": "li", "content": "span", "linkHtml": "span"}
    tag = ("ol" if (el.get("listType") or "").lower() == "ordered" else "ul") if el.tag == "list" else names.get(el.tag, el.tag)
    node = _Node(tag, {"style": "font-weight: bold"} if "bold" in (el.get("styleCode") or "").lower() else {})
    if el.text:
        node.children.append(el.text)
    for child in el:
        if isinstance(child.tag, str):
            node.children.append(_from_xml(child, depth + 1) if depth < MAX_DEPTH else "".join(child.itertext()))
        if child.tail:
            node.children.append(child.tail)
    return node


class _Line:
    """One line. ``gap``: a paragraph's edge rather than a line, which is a blank line only where the source left no blank ones itself."""
    __slots__ = ("text", "heading", "gap")

    def __init__(self, text: str = "", heading: Optional[str] = None, gap: bool = False) -> None:
        self.text = text
        self.heading = heading      # "sure" for a heading by its tag, "bold" for a short line all in bold
        self.gap = gap


class _Writer:
    def __init__(self) -> None:
        self.lines: list[_Line] = []
        self.current = ""
        self.prefix = ""
        self.bold = True            # whether everything on this line so far is
        self.spacers = False        # the source spaces its paragraphs itself, with empty ones

    def add(self, text: str, bold: bool) -> None:
        if not self.current:
            text = text.lstrip(" ")
        elif self.current.endswith(" "):
            text = text.lstrip(" ")
        if not text:
            return
        if text.strip() and not bold:
            self.bold = False
        self.current += text

    def end_line(self, forced: bool = False) -> None:
        text = self.current.replace("\xa0", " ").strip()
        if text:
            heading = "bold" if self.bold and not self.prefix and _can_head(text) else None
            self.lines.append(_Line(self.prefix + text, heading))
            self.prefix = ""
        elif self.current:
            self.lines.append(_Line())
            self.spacers = True
        elif forced:
            self.lines.append(_Line())
        self.current = ""
        self.bold = True

    def edge(self) -> None:
        self.end_line()
        self.lines.append(_Line(gap=True))

    def blank(self) -> None:
        self.end_line()
        self.lines.append(_Line())

    def settled(self) -> list[_Line]:
        self.end_line()
        return self.lines


def _can_head(text: str) -> bool:
    """Short, and not a sentence or a "Name: value" that happens to be in bold."""
    return (len(text) <= _MAX_HEADING and any(c.isalpha() for c in text) and text[-1] not in ".,;"
            and ":" not in text.rstrip(":"))


def _walk(node: _Node, out: _Writer, *, bold: bool = False, pre: bool = False, lists: int = 0) -> None:
    for child in node.children:
        if isinstance(child, str):
            if pre:
                _preformatted(child, out, bold)
            else:
                out.add(_SPACE.sub(" ", child), bold)
            continue
        tag, style = child.tag, child.attrs.get("style", "")
        if tag in _SKIPPED or _HIDDEN.search(style):
            continue
        heavy = bold or tag in ("b", "strong") or bool(_BOLD.search(style))
        if tag == "br":
            out.end_line(forced=True)
        elif tag == "table":
            _table(child, out, lists)
        elif tag in _HEADINGS:
            _heading(child, out)
        elif tag in ("ul", "ol"):
            _list(child, out, heavy, lists)
        elif tag in _BLOCKS:
            spaced = tag in _SPACED and not _TIGHT.search(style)
            (out.edge if spaced else out.end_line)()
            _walk(child, out, bold=heavy, pre=pre or tag == "pre", lists=lists)
            (out.edge if spaced else out.end_line)()
        else:
            _walk(child, out, bold=heavy, pre=pre, lists=lists)


def _preformatted(text: str, out: _Writer, bold: bool) -> None:
    parts = text.replace("\r\n", "\n").split("\n")
    for i, part in enumerate(parts):
        if i:
            line = out.current.expandtabs(8).replace("\xa0", " ").rstrip()
            out.lines.append(_Line(out.prefix + line))
            out.current = out.prefix = ""
        out.current += part
    if not bold and text.strip():
        out.bold = False


def _heading(node: _Node, out: _Writer) -> None:
    inner = _Writer()
    _walk(node, inner)
    text = " ".join(line.text for line in inner.settled() if line.text)
    if text:
        out.blank()
        out.lines.append(_Line(text, "sure"))


def _list(node: _Node, out: _Writer, bold: bool, lists: int) -> None:
    out.end_line()
    numbered, count = node.tag == "ol", 0
    alone = sum(1 for c in node.children if isinstance(c, _Node) and c.tag == "li") == 1
    for item in node.children:
        if isinstance(item, str):
            if item.strip():
                out.add(_SPACE.sub(" ", item), bold)
            continue
        if item.tag in ("ul", "ol"):
            _list(item, out, bold, lists + 1)
            continue
        if item.tag == "caption":
            _heading(item, out)
            continue
        out.end_line()
        captions = [c for c in item.children if isinstance(c, _Node) and c.tag == "caption"]
        for caption in captions:
            _heading(caption, out)
        inner = _Node("li")
        inner.children = [c for c in item.children if c not in captions]
        if captions or alone and _has_blocks(inner):      # a note sent as the one item in a list, under its author and date
            _walk(inner, out, bold=bold, lists=lists)
            out.edge()
            continue
        count += 1
        out.prefix = "  " * lists + (f"{count}. " if numbered else BULLET)
        start = len(out.lines)
        _walk(inner, out, bold=bold, lists=lists + 1)
        out.end_line()
        out.prefix = ""
        _within_item(out.lines[start:], "  " * (lists + 1))
        # An item's own paragraphs don't push the items apart.
        while out.lines and out.lines[-1].gap:
            out.lines.pop()
    out.edge()


def _within_item(lines: list[_Line], indent: str) -> None:
    """An item's further lines are set in from the margin, which is what says they belong to it."""
    for line in [line for line in lines if line.text][1:]:
        line.heading = None
        if "\t" not in line.text and not line.text.startswith(" "):
            line.text = indent + line.text


def _has_blocks(node: _Node) -> bool:
    return sum(1 for c in node.children if isinstance(c, _Node) and (c.tag in _SPACED or c.tag == "table")) > 1


def _rows(table: _Node) -> Iterable[_Node]:
    for child in table.children:
        if isinstance(child, _Node):
            if child.tag == "tr":
                yield child
            elif child.tag in ("thead", "tbody", "tfoot"):
                yield from _rows(child)


def _table(node: _Node, out: _Writer, lists: int) -> None:
    """A table of values stays one. Tables are also how HTML lays out a page: a bullet beside its text, a section beside another."""
    for caption in (c for c in node.children if isinstance(c, _Node) and c.tag == "caption"):
        _heading(caption, out)
    out.blank()
    pending: list[list[str]] = []

    def put_rows() -> None:
        if not pending:
            return
        width = max(len(r) for r in pending)
        filled = [r + [""] * (width - len(r)) for r in pending]
        used = [i for i in range(width) if any(r[i] for r in filled)]
        out.lines.extend(_Line("\t".join(r[i] for i in used).rstrip("\t")) for r in filled)
        pending.clear()

    for row in _rows(node):
        cells: list[list[_Line]] = []
        for cell in row.children:
            if isinstance(cell, _Node) and cell.tag in ("td", "th"):
                inner = _Writer()
                _walk(cell, inner, lists=lists)
                cells.append(inner.settled())
                out.spacers = out.spacers or (inner.spacers and len(inner.lines) > 2)
        words = [[line for line in cell if line.text] for cell in cells]
        filled = [(i, cell) for i, cell in enumerate(words) if cell]
        if not filled:
            continue
        first = filled[0][1][0].text
        if len(filled) == 1:
            put_rows()
            out.lines.extend(cells[filled[0][0]])
        elif len(filled) == 2 and len(filled[0][1]) == 1 and _MARKER.match(first):
            put_rows()
            marker = f"{first} " if first[0] in "(0123456789" else BULLET
            rest = filled[1][1]
            out.lines.append(_Line("  " * lists + marker + rest[0].text.removeprefix(BULLET)))
            out.lines.extend(rest[1:])
        elif any(sum(len(line.text) for line in cell) > _LAYOUT_CELL for cell in words):
            put_rows()
            for i, _ in filled:
                out.lines.append(_Line())
                out.lines.extend(cells[i])
        else:
            pending.append([_cell_text(cell) for cell in words])
    put_rows()
    out.blank()


def _cell_text(lines: list[_Line]) -> str:
    text = ""
    for line in lines:
        part = line.text.replace("\t", " ").strip().removeprefix(BULLET)
        text += part if not text else f" {part}" if text[-1] in ":,;.-" else f"; {part}"
    return text


def _finish(out: _Writer) -> str:
    lines = out.settled()
    bold = [line for line in lines if line.heading == "bold"]
    # Where most of a document is in bold, bold says nothing about what's a heading.
    trust_bold = len(bold) * 2 <= sum(1 for line in lines if line.text)
    text: list[str] = []
    for line in lines:
        if line.gap:
            if not out.spacers:
                text.append("")
        elif line.heading == "sure" or line.heading == "bold" and trust_bold:
            text.extend(("", HEADING + line.text))
        else:
            text.append(line.text)
    return tidy("\n".join(text))


def html_to_text(html: str) -> str:
    tree = _Tree()
    tree.feed(html)
    tree.close()
    out = _Writer()
    _walk(tree.root, out)
    return _finish(out)


def cda_to_text(root: Element) -> str:
    """A C-CDA document's sections, each under its title. (Its header, all codes and addresses, isn't part of what's written for reading.)
    ``root`` has its names without their namespace, as ccda.parse_xml gives them."""
    parts: list[str] = []

    def section(el: Element, depth: int) -> None:
        heading = el.find("title")
        title = _SPACE.sub(" ", "".join(heading.itertext())).strip() if heading is not None else ""
        body = narrative_to_text(el.find("text"), title)
        if body:
            parts.append(f"{HEADING}{title}\n{body}" if title else body)
        if depth < MAX_DEPTH:
            for nested in el.findall("component/section"):
                section(nested, depth + 1)

    for top in root.findall("component/structuredBody/component/section"):
        section(top, 0)
    return "\n\n".join(parts)


def narrative_to_text(body: Optional[Element], title: str = "") -> str:
    """One section's text. Some systems begin it with the section's title again, which is left out."""
    if body is None:
        return ""
    out = _Writer()
    _walk(_from_xml(body), out)
    text = _finish(out)
    first, _, rest = text.partition("\n")
    same = title and first.removeprefix(HEADING).rstrip(": ").lower() == title.rstrip(": ").lower()
    return rest.strip("\n") if same else text


_BULLET_LINE = re.compile(r"^([ \t]*)[•·▪◦‣●○■][ \t]*(?=\S)")
_BARE_BULLET = re.compile(r"^[ \t]*[•·▪◦‣●○■][ \t]*$")


def whole(value: Any) -> Any:
    """``value`` (text, or JSON) without halves of a character. A system that cuts a text to length can leave half an emoji, which
    can't be stored or sent; a pair sent as two halves is put together."""
    try:
        json.dumps(value, ensure_ascii=False, default=str).encode()
    except UnicodeEncodeError:
        return _mended(value)
    except RecursionError:
        pass
    return value


def _mended(value: Any) -> Any:
    if isinstance(value, str):
        return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    if isinstance(value, dict):
        return {_mended(k): _mended(v) for k, v in value.items()}
    return [_mended(v) for v in value] if isinstance(value, list) else value


def tidy(text: str) -> str:
    """One kind of line ending, space and bullet, no bullet on a line of its own, and never more than one blank line."""
    text = _INVISIBLE.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).replace("\xa0", " ").replace(" ", " ")
    out: list[str] = []
    waiting = False         # a bullet whose words are still to come
    for line in text.split("\n"):
        line = line.rstrip()
        if _BARE_BULLET.match(line):
            waiting = True
            continue
        if waiting:
            if not line:
                continue
            line, waiting = BULLET + line.lstrip(), False
        out.append(_BULLET_LINE.sub(lambda m: m.group(1) + BULLET, line))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip("\n").rstrip()


def repair(text: str) -> str:
    """HTML read before this reader was: its file's own line breaks were kept as if they were the note's. Where the note spaced its
    paragraphs with empty ones (a no-break space on a line of its own), those are the real gaps, and the rest are only line ends."""
    lines = text.replace("\r\n", "\n").split("\n")
    if any("\xa0" in line and not line.strip() for line in lines):
        lines = ["" if "\xa0" in line and not line.strip() else line for line in lines if line.strip() or "\xa0" in line]
    return tidy("\n".join(lines))


def unmarked(text: Optional[str]) -> str:
    """Without the heading marks, for what leaves the app as plain text."""
    return re.sub(r"^## ", "", text or "", flags=re.M)
