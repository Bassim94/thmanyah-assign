"""Build the PDF reports from their Markdown sources.

    python report/build.py            # both languages
    python report/build.py en         # one of them

Requires markdown-it-py, pypdf and Microsoft Edge or Google Chrome.
The diagrams are drawn with Mermaid, which is loaded from the internet.
"""

import html
import io
import logging
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from markdown_it import MarkdownIt
from pypdf import PdfWriter
from pypdf.generic import NameObject, TextStringObject

logging.getLogger("pypdf").setLevel(logging.ERROR)  # Edge counts its objects wrongly, which does no harm.

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "source"
REPORTS = {
    "en": {"dir": "ltr", "contents": "Contents", "pdf": "Report-English.pdf"},
    "ar": {"dir": "rtl", "contents": "المحتويات", "pdf": "Report-Arabic.pdf"},
}
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
]
# Compact diagrams, so that their text stays readable on paper.
MERMAID = """{
    startOnLoad: true, theme: "base",
    themeVariables: {
        fontFamily: "Segoe UI", fontSize: "15px", primaryColor: "#ffffff", primaryTextColor: "#1c2428",
        primaryBorderColor: "#0b5563", lineColor: "#5b6b72", clusterBkg: "#f3f6f7", clusterBorder: "#b9c6cb",
        edgeLabelBackground: "#ffffff"},
    flowchart: {nodeSpacing: 22, rankSpacing: 30, padding: 9, wrappingWidth: 280, subGraphTitleMargin: {top: 3, bottom: 7}}
}"""


# English words, numbers and units, such as "48.8 TiB" or "1920 × 1080".
LATIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\xa0 .,:/+×=%_()-]*[A-Za-z0-9%+)]")
UNIT = re.compile(r"(?<=\d) (?=(?:[KMGTE]i?B|[KkM]bps|ms|s|%)\b|×|%)|(?<=×) (?=\d)")
# The same for amounts inside diagrams, with invisible characters instead of a tag.
AMOUNT = re.compile(r"\d[\d.,]* (?:[KMGTE]i?B|[KkM]bps)")
ISOLATED = "\u2066\\g<0>\u2069"


def keep_order(text):
    """Stop Arabic text from reversing the English parts inside it."""
    def wrap(match):
        part = match[0]
        if re.match(r"\d\.\s", part):  # The number of a list item stays on the right.
            return part[:3] + keep_order(part[3:])
        if part.endswith(")") and "(" not in part:
            return keep_order(part[:-1]) + ")"
        if re.fullmatch(r"[\d.,%]+", part):
            return part
        return f'<bdi dir="ltr">{part}</bdi>'

    return LATIN.sub(wrap, text)


def to_html(text, arabic):
    """Convert Markdown, and return the page and its headings."""
    def write(part):
        part = UNIT.sub("\xa0", part)  # A number and its unit stay on one line.
        return keep_order(part) if arabic else part

    markdown = MarkdownIt("commonmark", {"html": True}).enable("table")
    markdown.add_render_rule(
        "text", lambda self, tokens, i, options, env: write(html.escape(tokens[i].content, quote=False)))
    page = markdown.render(text)
    page = re.sub(
        r'<pre><code class="language-mermaid">(.*?)</code></pre>',
        lambda m: f'<pre class="mermaid" dir="ltr">{AMOUNT.sub(ISOLATED, m[1])}</pre>', page, flags=re.S)

    # An image alone in a paragraph becomes a figure. Its title is the width in percent.
    page = re.sub(
        r'<p><img src="([^"]+)" alt="([^"]*)" title="(\d+)" /></p>',
        lambda m: f'<figure><img src="{(SOURCE / m[1]).resolve().as_uri()}" style="width:{m[3]}%">'
                  f'<figcaption>{write(m[2])}</figcaption></figure>', page)

    headings = []

    def number(match):
        level, title = int(match[1]), match[2]
        headings.append((level, title))
        return f'<h{level} id="h{len(headings)}">{title}</h{level}>'

    return re.sub(r"<h([1-3])>(.*?)</h\1>", number, page), headings


def contents(headings, pages, title):
    rows = "".join(
        f'<a class="l{level}" href="#h{i}"><span>{text}</span><i></i><b>{pages[i - 1] if pages else ""}</b></a>'
        for i, (level, text) in enumerate(headings, 1) if level < 3)
    return f'<nav><p class="toc-title">{title}</p>{rows}</nav>'


def outline(parent):
    """The entries of the PDF outline, in reading order."""
    entry = parent.get("/First")
    while entry:
        entry = entry.get_object()
        yield entry
        yield from outline(entry)
        entry = entry.get("/Next")


def build(language):
    report = REPORTS[language]
    text = (SOURCE / f"report-{language}.md").read_text(encoding="utf-8")
    body, headings = to_html(text, language == "ar")
    title = html.escape(re.search(r'class="title">(.*?)<', text)[1])
    style = (SOURCE / "report.css").read_text(encoding="utf-8")
    browser = next(path for path in BROWSERS if Path(path).exists())

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page, pdf = Path(folder, "page.html"), Path(folder, "page.pdf")
        pages = None
        # The first pass finds the page of each heading, the second prints the contents with them.
        for _ in range(2):
            page.write_text(
                f'<!DOCTYPE html><html lang="{language}" dir="{report["dir"]}"><meta charset="utf-8">'
                f'<title>{title}</title><style>{style}</style>'
                + body.replace("<!-- toc -->", contents(headings, pages, report["contents"]))
                + '<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>'
                f'<script>mermaid.initialize({MERMAID})</script>',
                encoding="utf-8")
            subprocess.run([
                browser, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={folder}/browser",
                "--allow-file-access-from-files", "--no-pdf-header-footer", "--generate-pdf-document-outline",
                "--virtual-time-budget=20000", f"--print-to-pdf={pdf}", page.as_uri(),
            ], check=True, capture_output=True, timeout=120)
            document = PdfWriter(clone_from=io.BytesIO(pdf.read_bytes()))
            entries = list(outline(document.root_object["/Outlines"]))
            if len(entries) != len(headings):
                raise SystemExit(f"{language}: {len(headings)} headings, but {len(entries)} in the PDF")
            numbers = {sheet.indirect_reference.idnum: number for number, sheet in enumerate(document.pages, 1)}
            pages = [numbers[entry["/Dest"][0].idnum] for entry in entries]

    # The browser repeats some titles in the outline and reorders the Arabic ones, so write them again.
    for entry, (_, text) in zip(entries, headings):
        entry[NameObject("/Title")] = TextStringObject(html.unescape(re.sub(r"<[^>]+>", "", text)))
    target = HERE / report["pdf"]
    document.write(target)
    return f"{target.name}: {len(numbers)} pages, {target.stat().st_size / 1e6:.1f} MB"


if __name__ == "__main__":
    with ThreadPoolExecutor() as pool:
        for line in pool.map(build, sys.argv[1:] or REPORTS):
            print(line)
