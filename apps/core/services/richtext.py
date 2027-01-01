import html
import re
from html.parser import HTMLParser

from django.utils.safestring import mark_safe

ALLOWED_TAGS = {
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "strike",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "a",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "blockquote",
    "code",
    "pre",
    "hr",
    "span",
}
VOID_TAGS = {"br", "hr"}
ALLOWED_ATTRS = {
    "a": {"href", "title", "target"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}
SAFE_URL_RE = re.compile(r"^(https?://|mailto:|/)", re.IGNORECASE)
HTML_TAG_RE = re.compile(
    r"<(p|br|div|ul|ol|li|strong|b|em|i|u|s|h[1-4]|table|tr|td|th|a|blockquote|pre|code)\b", re.IGNORECASE
)


class _SafeHTMLSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._stack: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "div":
            t = "p"
        if t not in ALLOWED_TAGS:
            return
        allowed = ALLOWED_ATTRS.get(t, set())
        attr_strs = []
        for k, v in attrs:
            kl = k.lower()
            if kl not in allowed or v is None:
                continue
            if kl == "href" and not SAFE_URL_RE.match(v.strip()):
                continue
            attr_strs.append(f' {kl}="{html.escape(v, quote=True)}"')
        self.parts.append(f"<{t}{''.join(attr_strs)}>")
        if t not in VOID_TAGS:
            self._stack.append(t)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if t == "div":
            t = "p"
        if t in self._stack:
            while self._stack:
                popped = self._stack.pop()
                self.parts.append(f"</{popped}>")
                if popped == t:
                    break

    def handle_data(self, data):
        if self._skip_depth:
            return
        self.parts.append(html.escape(data))

    def get_html(self) -> str:
        while self._stack:
            self.parts.append(f"</{self._stack.pop()}>")
        return "".join(self.parts)


def sanitize_html(raw: str) -> str:
    if not raw:
        return ""
    parser = _SafeHTMLSanitizer()
    parser.feed(raw)
    parser.close()
    return parser.get_html()


def _inline_md(escaped_line: str) -> str:
    escaped_line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped_line)
    escaped_line = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped_line)
    return escaped_line


def _markdown_like_to_html(text: str) -> str:
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    in_ul = False
    in_table = False
    table_header_done = False

    def close_list():
        nonlocal in_ul
        if in_ul:
            out.append("</ul>")
            in_ul = False

    def close_table():
        nonlocal in_table, table_header_done
        if in_table:
            out.append("</tbody></table>")
            in_table = False
            table_header_done = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            close_list()
            close_table()
            continue

        # Simple markdown pipe table
        if line.startswith("|") and line.endswith("|"):
            close_list()
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            if not in_table:
                out.append("<table><thead><tr>")
                for c in cells:
                    out.append(f"<th>{_inline_md(html.escape(c))}</th>")
                out.append("</tr></thead><tbody>")
                in_table = True
                table_header_done = True
            else:
                out.append("<tr>")
                for c in cells:
                    out.append(f"<td>{_inline_md(html.escape(c))}</td>")
                out.append("</tr>")
            continue
        else:
            close_table()

        # Bullet item (* item or - item)
        if re.match(r"^[\*\-]\s+", line):
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            body = re.sub(r"^[\*\-]\s+", "", line)
            out.append(f"<li>{_inline_md(html.escape(body))}</li>")
            continue
        else:
            close_list()

        out.append(f"<p>{_inline_md(html.escape(line))}</p>")

    close_list()
    close_table()
    return "".join(out)


def render_rich_text(value: str | None):
    if not value:
        return ""
    s = str(value)
    if HTML_TAG_RE.search(s):
        return mark_safe(sanitize_html(s))
    return mark_safe(_markdown_like_to_html(s))
