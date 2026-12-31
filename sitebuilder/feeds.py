"""Feed generation."""

from __future__ import annotations

import datetime
import functools
import html
import markdown
import re
from markdown.extensions.toc import slugify
from urllib.parse import urljoin

from .markup import absolute


class FeedMixin:
    """Methods of Site: feed generation."""

    # feed
    def build_feed(self) -> None:
        """Write atom.xml from content/<feed_page>.md: each '## title' with a '*YYYY-MM-
        DD*' line is a post."""
        stem = self.cfg.feed_page
        src = self.content / f"{stem}.md"
        if not src.exists():
            raise SystemExit(f"site.toml: feed_page '{stem}' has no content/{stem}.md")
        base = self.cfg.url.rstrip("/") + "/"
        parts = re.split(r"^## (.+)$", src.read_text(encoding="utf-8"), flags=re.M)
        entries = []
        taken: set[str] = set()
        for title, body in zip(parts[1::2], parts[2::2], strict=False):
            # numbered like the page's own ids, so that a repeated title stays apart
            slug = first = slugify(title.strip(), "-")
            number = 0
            while slug in taken:
                number += 1
                slug = f"{first}_{number}"
            taken.add(slug)
            m = re.search(r"^\*(\d{4}-\d{2}-\d{2})\*[ \t]*$", body, re.M)
            if not m:
                continue
            body = re.sub(r"\n---\s*$", "", body.replace(m.group(0), "", 1).strip())
            content = markdown.markdown(
                body, extensions=["tables", "fenced_code", "sane_lists"]
            )
            entries.append((m.group(1), title.strip(), slug, content))
        entries.sort(reverse=True)
        esc = functools.partial(html.escape, quote=True)
        updated = entries[0][0] if entries else datetime.date.today().isoformat()
        xml = [
            '<?xml version="1.0" encoding="utf-8"?>',
            '<feed xmlns="http://www.w3.org/2005/Atom">',
            f"  <title>{esc(self.cfg.name)}</title>",
            f'  <link href="{base}atom.xml" rel="self"/>',
            f'  <link href="{base}"/>',
            f"  <id>{base}</id>",
            f"  <updated>{updated}T00:00:00Z</updated>",
            f"  <author><name>{esc(self.cfg.name)}</name></author>",
        ]
        for date, title, slug, content in entries:
            url = f"{urljoin(base, self.page_url(stem))}#{slug}"
            xml += [
                "  <entry>",
                f"    <title>{esc(title)}</title>",
                f'    <link href="{url}"/>',
                f"    <id>{url}</id>",
                f"    <updated>{date}T00:00:00Z</updated>",
                f'    <content type="html">{esc(absolute(content, url))}</content>',
                "  </entry>",
            ]
        xml.append("</feed>")
        (self.out / "atom.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")
        print(f"content/{stem}.md -> atom.xml ({len(entries)} posts)")
