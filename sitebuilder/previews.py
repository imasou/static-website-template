"""Images of PDF pages shown inside a page."""

from __future__ import annotations

import glob
import html
import pathlib
import re
import shutil
import subprocess
from urllib.parse import quote

from .markup import png_size

# Phone-sized widths for the resume preview images. The full-size render is always added
# as the
# largest one, so the browser picks the smallest file that is still sharp on its screen.
PREVIEW_WIDTHS = (480, 720, 960)
# WebP quality; plenty for text, and much smaller than PNG
PREVIEW_QUALITY = 70


def rendered(folder: pathlib.Path, stem: str) -> list[pathlib.Path]:
    """The page images of one PDF, in page order: <stem>-<number>.png and no other."""
    name = re.compile(re.escape(stem) + r"-(\d+)\.png")
    found = [
        (int(m.group(1)), path)
        for path in folder.glob(f"{glob.escape(stem)}-*.png")
        if (m := name.fullmatch(path.name))
    ]
    return [path for _, path in sorted(found)]


class PreviewMixin:
    """Methods of Site: images of pdf pages shown inside a page."""

    # Resume preview
    def _render_pdf(self, pdf: pathlib.Path) -> list[str]:
        """Render each PDF page to .cache/preview/<name>-<n>.png. Empty list if no
        renderer exists."""
        out = self.cache / "preview"
        out.mkdir(parents=True, exist_ok=True)
        old = rendered(out, pdf.stem)
        if old and all(p.stat().st_mtime >= pdf.stat().st_mtime for p in old):
            return [p.name for p in old]
        for p in old:
            p.unlink()
        exe = shutil.which("pdftoppm")
        if exe:
            subprocess.run(
                [exe, "-png", "-r", "180", str(pdf), str(out / pdf.stem)], check=True
            )
        else:
            try:
                # pymupdf
                import fitz
            except ImportError:
                print(
                    (
                        f"! no PDF renderer found, using the browser's "
                        f"viewer for {pdf.name}"
                    )
                )
                return []
            for i, page in enumerate(fitz.open(pdf), 1):
                page.get_pixmap(dpi=180).save(out / f"{pdf.stem}-{i}.png")
        return [p.name for p in rendered(out, pdf.stem)]

    def _preview_img(
        self,
        href: str,
        png: pathlib.Path,
        dest: pathlib.Path,
        alt: str,
        sizes: str = "calc(100vw - 3rem)",
    ) -> str:
        """Write one rendered page into dest/ and return its <a><img> tag.

        With Pillow installed the page becomes several WebP files of different widths
        (srcset), so a
        phone downloads one small file instead of a full-size PNG. Without it, the PNG
        is copied as is.
        """
        w, h = png_size(png)
        try:
            from PIL import Image
        except ImportError:
            print(
                (
                    "! Pillow is not installed, so the resume preview "
                    "stays a full-size PNG (pip install pillow)"
                )
            )
            shutil.copyfile(png, dest / png.name)
            return (
                f'<a href="{href}"><img '
                f'src="preview/{quote(png.name)}" width="{w}" '
                f'height="{h}" '
                f'loading="lazy" decoding="async" alt="{html.escape(alt)}"></a>'
            )
        widths = sorted({x for x in PREVIEW_WIDTHS if x < w} | {w})
        entries = []
        with Image.open(png) as master:
            master = master.convert("RGB")
            for width in widths:
                name = f"{png.stem}-{width}.webp"
                img = (
                    master
                    if width == w
                    else master.resize((width, round(h * width / w)), Image.LANCZOS)
                )
                img.save(dest / name, "WEBP", quality=PREVIEW_QUALITY, method=6)
                entries.append((name, width))
        fallback = entries[min(1, len(entries) - 1)][
            0
            # For browsers that ignore srcset
        ]
        srcset = ", ".join(f"preview/{quote(n)} {x}w" for n, x in entries)
        # sizes: how wide the image is drawn, so the browser can pick a file. The
        # default is the narrow
        # layout, where it fills the column (the viewport minus 1.5rem padding on each
        # side).
        return (
            f'<a href="{href}"><img src="preview/{quote(fallback)}" srcset="{srcset}" '
            f'sizes="{sizes}" width="{w}" height="{h}" loading="lazy" decoding="async" '
            f'alt="{html.escape(alt)}"></a>'
        )

    def _page_images(
        self, src: str, pdf: pathlib.Path, names: list[str], **options
    ) -> str:
        """One responsive image per rendered PDF page."""
        dest = self.out / "preview"
        dest.mkdir(exist_ok=True)
        return "\n".join(
            self._preview_img(
                src,
                self.cache / "preview" / name,
                dest,
                f"{pdf.name}, page {i}",
                **options,
            )
            for i, name in enumerate(names, 1)
        )

    def _phone_pages(self, pdf: pathlib.Path) -> list[str]:
        """The page images, or none if the PDF cannot be rendered."""
        try:
            return self._render_pdf(pdf) if pdf.exists() else []
        except Exception as exc:  # a bad PDF or renderer must not break the build
            print(
                f"! could not render {pdf.name} for phones "
                f"({exc.__class__.__name__}); viewer only"
            )
            return []

    def _viewer(self, label: str, src: str, pdf: pathlib.Path) -> str:
        """The browser's PDF viewer, with page images for narrow screens."""
        viewer = (
            f'<object data="{src}#toolbar=0&amp;navpanes=0&amp;view=FitH" '
            f'type="application/pdf" aria-label="{html.escape(label)}">'
            f'<p><a href="{src}">Open {html.escape(pdf.name)}</a></p></object>'
        )
        # CSS shows the images on narrow screens only; they load lazily
        names = self._phone_pages(pdf)
        if not names:
            return f'<div class="pdf">\n{viewer}\n</div>'
        return (
            f'<div class="pdf pdf-viewer">\n{viewer}\n</div>\n'
            f'<div class="pdf pdf-images">\n'
            + self._page_images(src, pdf, names)
            + "\n</div>"
        )

    def _preview(self, label: str, src: str) -> str:
        """The collapsible preview of one PDF."""
        pdf = self.static / src
        wanted = self.cfg.pdf_preview == "images" and pdf.exists()
        pages = self._phone_pages(pdf) if wanted else []
        if pages:
            # real image files keep the HTML small and load lazily
            sizes = "(max-width: 64rem) calc(100vw - 3rem), calc(100vw - 30rem)"
            images = self._page_images(src, pdf, pages, sizes=sizes)
            inner = f'<div class="pdf">\n{images}\n</div>'
        else:
            inner = self._viewer(label, src, pdf)
        return (
            f'<details class="preview">\n<summary>{html.escape(label)}</summary>\n'
            f"{inner}\n</details>"
        )

    def expand_pdfs(self, body: str) -> str:
        """Turn the Markdown image ![label](file.pdf) into a collapsible preview."""
        return re.sub(
            r'<p><img alt="([^"]*)" src="([^"]+\.pdf)" ?/></p>',
            lambda m: self._preview(m.group(1), m.group(2)),
            body,
        )
