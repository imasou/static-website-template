"""Builds every page into public/."""

from __future__ import annotations

import datetime
import html
import markdown
import pathlib
import re
import shutil

from .feeds import FeedMixin
from .markup import collapsible
from .markup import external_links
from .markup import flatten
from .paths import ROOT
from .previews import PreviewMixin
from .settings import Config
from .template import SOURCE_ICON
from .template import TEMPLATE
from .template import THEME_SNIPPET


class Site(PreviewMixin, FeedMixin):
    """The Site part of the builder."""

    def __init__(
        self,
        root: pathlib.Path = ROOT,
        out: pathlib.Path | None = None,
        clean_urls: bool = False,
    ):
        """Read settings and remember where files live."""
        self.root = pathlib.Path(root)
        self.cfg = Config.load(self.root / "site.toml")
        # pages, written in Markdown
        self.content = self.root / "content"
        # Copied as-is into the output
        self.static = self.root / "static"
        self.out = pathlib.Path(out) if out else self.root / "public"
        # Only used when pdf_preview = "images"
        self.cache = self.root / ".cache"
        self.clean_urls = clean_urls

    # urls
    def page_url(self, stem: str) -> str:
        """Address of a page."""
        if self.clean_urls:
            return "/" if stem == "index" else f"/{stem}"
        return f"{stem}.html"

    # pages
    def _clean_links(self, page: str) -> str:
        """With clean URLs, turn links to this site's own pages (notes.html) into
        /notes."""
        stems = {stem for stem, _ in self.cfg.pages}

        def repl(m: re.Match) -> str:
            """Add the new-tab attributes to one link."""
            return (
                f'href="{self.page_url(m.group(1))}{m.group(2) or ""}"'
                if m.group(1) in stems
                else m.group(0)
            )

        return re.sub(r'href="([\w-]+)\.html(#[^"]*)?"', repl, page)

    def _page_list(self, current: str) -> str:
        """The right-hand list of pages and sites."""
        cfg = self.cfg
        if len(cfg.pages) < 2 and not cfg.other_sites:
            return ""
        links = [
            f'      <a href="{self.page_url(stem)}"'
            + (' aria-current="page"' if stem == current else "")
            + f">{html.escape(label)}</a>"
            for stem, label in cfg.pages
        ]
        for label, url in cfg.other_sites:
            links.append(
                (
                    f'      <a class="ext" '
                    f'href="{html.escape(url)}">{html.escape(label)}</a>'
                )
            )
        return (
            '\n  <nav class="side pages" aria-label="pages">\n    <div class="track">\n'
            + "\n".join(links)
            + "\n    </div>\n  </nav>"
        )

    def render_page(
        self, stem: str, styles: str, feed_head: str, feed_button: str
    ) -> str:
        """Turn one Markdown file into a page."""
        cfg = self.cfg
        src = self.content / f"{stem}.md"
        if not src.exists():
            raise SystemExit(
                f"site.toml lists page '{stem}' but content/{stem}.md does not exist"
            )
        md = markdown.Markdown(
            extensions=["tables", "fenced_code", "toc", "sane_lists"]
        )
        body = collapsible(
            self.expand_pdfs(md.convert(src.read_text(encoding="utf-8")))
        )
        tokens = list(flatten(md.toc_tokens))
        # toc names come with & and < already escaped
        h1 = next((html.unescape(t["name"]) for t in tokens if t["level"] == 1), stem)
        sections = "\n".join(
            f'      <a href="#{t["id"]}">{html.escape(html.unescape(t["name"]))}</a>'
            for t in tokens
        )
        footer = (
            '<footer class="foot">\n'
            f'  <a class="source" href="{html.escape(cfg.source_url)}" rel="noopener" '
            f'aria-label="source" title="source">{SOURCE_ICON}</a>\n'
            "</footer>\n"
            if cfg.source_url
            else ""
        )
        page = TEMPLATE.format(
            title=html.escape(cfg.name if stem == "index" else f"{h1} - {cfg.name}"),
            description=(
                (
                    f'<meta name="description" '
                    f'content="{html.escape(cfg.description, quote=True)}">'
                )
                if cfg.description
                else ""
            ),
            theme_snippet=THEME_SNIPPET,
            styles=styles,
            preload="\n".join(
                (
                    f'<link rel="preload" href="fonts/{f}" as="font" '
                    f'type="font/woff2" crossorigin>'
                )
                for f in cfg.preload_fonts
            ),
            # warm the cache with the other pages so switching between them is quick
            prefetch="\n".join(
                f'<link rel="prefetch" href="{self.page_url(s)}">'
                for s, _ in cfg.pages
                if s != stem
            ),
            feed_head=feed_head,
            home=self.page_url("index"),
            address=html.escape(cfg.address),
            status=html.escape(cfg.status),
            updated=datetime.date.today().strftime("%B %Y").lower(),
            feed_button=feed_button,
            footer=footer,
            sections=sections,
            body=body,
            pages=self._page_list(stem),
        )
        page = external_links(page, (cfg.url, *(url for _, url in cfg.other_sites)))
        return self._clean_links(page) if self.clean_urls else page

    def build(self) -> None:
        """Build the whole site."""
        cfg = self.cfg
        if self.out.exists():
            shutil.rmtree(self.out)
        shutil.copytree(self.static, self.out)

        css = (self.static / "style.css").read_text(encoding="utf-8")
        styles = (
            f"<style>{css}</style>"
            if cfg.inline_css
            else '<link rel="stylesheet" href="style.css">'
        )
        feed_href = cfg.feed_url or ("atom.xml" if cfg.feed_page else "")
        feed_head = (
            f'<link rel="alternate" type="application/atom+xml" '
            f'title="{html.escape(cfg.name)}" '
            f'href="{html.escape(feed_href)}">'
            if feed_href
            else ""
        )
        feed_button = (
            f'<a href="{html.escape(feed_href)}" title="Atom feed">feed</a>'
            if feed_href
            else ""
        )

        for stem, _ in cfg.pages:
            page = self.render_page(stem, styles, feed_head, feed_button)
            (self.out / f"{stem}.html").write_text(page, encoding="utf-8")
            print(f"content/{stem}.md -> {stem}.html")
        if cfg.feed_page:
            self.build_feed()
