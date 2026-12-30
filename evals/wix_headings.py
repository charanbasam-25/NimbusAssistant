"""Extract Wix HTML sections while retaining the serving paragraph packer."""

from html.parser import HTMLParser

from ingest_corpus import make_synthetic_chunks, pack_sections
from nimbus_api.pii import mask_pii

HEADINGS = {"h2", "h3", "h4"}
BLOCKS = {"div", "p", "br", "li", "tr", "ul", "ol", "section", "blockquote", "pre"}


class Sections(HTMLParser):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.path = {}
        self.parts = []
        self.sections = []
        self.level = None
        self.skip = False

    def flush(self):
        text = "".join(self.parts).strip()
        self.parts.clear()
        if not text:
            return
        if self.level is not None:
            self.path = {k: v for k, v in self.path.items() if k < self.level}
            self.path[self.level] = " ".join(text.split())
        else:
            heading = " / ".join(self.path.values()) or self.title
            self.sections.append((heading, text))

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip = True
        elif tag in HEADINGS:
            self.flush()
            self.level = int(tag[1])
        elif tag in BLOCKS and self.level is None:
            self.flush()

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.skip = False
        elif tag in HEADINGS:
            self.flush()
            self.level = None
        elif tag in BLOCKS and self.level is None:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def heading_chunks(title, contents, html):
    parser = Sections(title)
    parser.feed(html or "")
    parser.close()
    parser.flush()
    if not parser.path or not parser.sections:
        return make_synthetic_chunks(title, contents)
    sections = [(mask_pii(h).text, mask_pii(p).text) for h, p in parser.sections]
    return pack_sections(sections)
