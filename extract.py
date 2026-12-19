#!/usr/bin/env python3
"""extract.py - reusable text extraction: PDF / image -> clean, page-marked .txt

For every page it decides by itself between
  * the PDF's own text layer (fast), and
  * OCR with Tesseract (when the page has no text layer, or the layer is corrupted:
    scrambled digits, swapped hamza "األحوال", dropped lam-alef "ال يمنع" ...).
If many pages of a file need OCR, the whole file is OCR'd so the output is consistent.

When OCR is used, readable article numbers are restored from the PDF text layer by page
position (Tesseract TSV boxes), even if OCR misses or merges heading lines.

Then it cleans the text (direction marks, tatweel, Arabic-Indic digits -> 0-9, spaces,
repeated headers/footers) and can check/repair the numbering of "article"-like lines.

Examples
    python extract.py law.pdf                          # -> extracted/law.txt
    python extract.py a.pdf b.pdf scan.png -o out_dir
    python extract.py book.pdf --pages 5-20 --mode ocr --dpi 400
    python extract.py law.pdf --check-numbering مادة            # report numbering gaps
    python extract.py law.pdf --check-numbering مادة --repair-numbering
    python extract.py law.pdf --compare old_clean.txt           # page-wise words + article numbers
    python extract.py law.pdf --allow-unreadable-articles        # do not fail on uncertain article numbers
    python extract.py book.pdf --lang eng --no-arabic-clean     # other languages

Needs: Python 3.9+, pypdfium2, Pillow, and the `tesseract` binary.
The OCR language model (e.g. ara.traineddata) is downloaded automatically if it is missing.
"""
import argparse
import csv
import difflib
import io
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
TESSDATA_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/{lang}.traineddata"

# ------------------------------------------------------------------ text cleaning
INVISIBLE = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")   # direction marks, BOM
TATWEEL = "\u0640"
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)           # Arabic-Indic + Persian

# Signs of a corrupted Arabic text layer (a clean text almost never has them):
CORRUPTION = [
    re.compile(r"(?<!\w)ال(?!\w)"),    # a lone "ال"  = dropped lam-alef ("ال يمنع" for "لا يمنع")
    re.compile(r"ا[أإآ]ل"),            # swapped hamza ("األحوال" for "الأحوال")
]


def corruption_hits(text):
    return sum(len(p.findall(text)) for p in CORRUPTION)


def clean_lines(text, arabic=True):
    out = []
    for line in text.splitlines():
        line = INVISIBLE.sub("", line)
        if arabic:
            line = line.replace(TATWEEL, "").translate(DIGITS)
        line = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if line:
            out.append(line)
    return out


ARTICLE_PREFIX = re.compile(r"^\s*ماد[هة]\s*[:：\-–—]?\s*(.*)$")
ARTICLE_DIGITS = re.compile(r"^[0-9٠-٩۰-۹]+[.،,:؛)]?$")


def article_number(line):
    """Return a complete article number, not a partial OCR match like '4' in '4ه'."""
    m = ARTICLE_PREFIX.match(line)
    if not m:
        return None
    rest = m.group(1).strip()
    token = rest.split(maxsplit=1)[0] if rest else ""
    if not ARTICLE_DIGITS.fullmatch(token):
        return None
    return re.match(r"[0-9٠-٩۰-۹]+", token).group(0).translate(DIGITS)


def article_anchors(textpage, page_height):
    """Return (top-to-bottom page position, number) for readable text-layer headings.

    Do not use PdfTextSearcher here: its match offsets can fail to correspond to
    line starts in PDFs containing RTL/bidi text. Walk the extracted lines instead,
    using a character-offset map to obtain the heading's PDF bounding box.
    """
    text = textpage.get_text_range()
    found = []
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")

        # Remove invisible controls and tatweel while preserving the source offset
        # for every remaining character. Digit translation is one-to-one.
        visible, raw_indices = [], []
        for j, ch in enumerate(line):
            if INVISIBLE.fullmatch(ch) or ch == TATWEEL:
                continue
            visible.append(ch.translate(DIGITS))
            raw_indices.append(offset + j)
        cleaned = "".join(visible)

        prefix = re.match(r"^\s*(ماد[هة])", cleaned)
        number = article_number(cleaned)
        if prefix and number is not None:
            char_pos = raw_indices[prefix.start(1)]
            try:
                _, bottom, _, top = textpage.get_charbox(char_pos)
                y = (page_height - (bottom + top) / 2) / page_height
                found.append((y, number))
            except (IndexError, TypeError, ValueError):
                # The caller compares this list with detected layer headings and
                # marks the page uncertain instead of inventing a position.
                pass
        offset += len(raw_line)
    return sorted(found)


def tsv_has_valid_header(tsv_text):
    """Return whether cached output looks like Tesseract TSV (including blank pages)."""
    reader = csv.DictReader(io.StringIO(tsv_text.lstrip("\ufeff")), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "height", "text", "block_num", "par_num", "line_num", "top", "left"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        return False
    return any(row.get("level") == "1" and row.get("height", "").isdigit() for row in reader)


def tsv_line_positions(tsv_text, rtl=True):
    """Read Tesseract TSV and return OCR lines and centers, normalized to page height."""
    if not tsv_has_valid_header(tsv_text):
        return []  # Missing/invalid TSV: caller treats alignment as uncertain.
    reader = csv.DictReader(io.StringIO(tsv_text.lstrip("\ufeff")), delimiter="\t", quoting=csv.QUOTE_NONE)
    groups = {}
    image_height = None
    for row in reader:
        try:
            if row["level"] == "1":
                image_height = int(row["height"])
            elif row["level"] == "5" and row["text"].strip():
                key = (row["block_num"], row["par_num"], row["line_num"])
                top, height = int(row["top"]), int(row["height"])
                item = groups.setdefault(key, {"words": [], "top": top, "bottom": top + height})
                item["words"].append((int(row["left"]), row["text"].strip()))
                item["top"] = min(item["top"], top)
                item["bottom"] = max(item["bottom"], top + height)
        except (KeyError, TypeError, ValueError):
            return []  # Do not guess positions from a malformed TSV row.
    if not image_height:
        return []
    out = []
    for item in groups.values():
        line = " ".join(word for _, word in sorted(
            item["words"], key=lambda pair: pair[0], reverse=rtl
        ))
        cleaned = clean_lines(line)
        if cleaned:
            out.append((cleaned[0], (item["top"] + item["bottom"]) / (2 * image_height)))
    return out


def merge_article_numbers(ocr_text, ocr_tsv, anchors, rtl=True, tol=0.018):
    """Use page position to transfer text-layer article numbers into OCR lines.

    OCR may miss or merge headings, so article lists are not paired by list index.
    Only a nearby OCR line that itself starts with مادة is replaced; missing headings
    are inserted at their text-layer vertical position. OCR body wording is retained.
    """
    if not tsv_has_valid_header(ocr_tsv):
        return "\n".join(clean_lines(ocr_text)), True

    # Build the OCR lines from TSV itself so each line has exactly one position.
    # Tesseract's TXT and TSV output can wrap/group lines differently.
    positions = tsv_line_positions(ocr_tsv, rtl=rtl)
    lines = [line for line, _ in positions]
    article_indices = [i for i, line in enumerate(lines) if ARTICLE_PREFIX.match(line)]
    used, inserted = set(), []
    for y, number in anchors:
        candidates = [(abs(positions[i][1] - y), i) for i in article_indices if i not in used]
        distance, index = min(candidates, default=(float("inf"), -1))
        if distance <= tol:
            m = ARTICLE_PREFIX.match(lines[index])
            rest = m.group(1).strip()
            parts = rest.split(maxsplit=1)
            if parts:
                token = parts[0]
                suffix = re.sub(r"^[0-9٠-٩۰-۹]+", "", token)
                if suffix not in {"مكرر", "مكررا", "مكررة"}:
                    rest = parts[1] if len(parts) > 1 else ""
                else:
                    rest = suffix + (f" {parts[1]}" if len(parts) > 1 else "")
            lines[index] = f"مادة {number}" + (f" {rest}" if rest else "")
            used.add(index)
        else:
            inserted.append((y, f"مادة {number}"))

    # Any OCR heading not backed by a text-layer anchor is ambiguous: fail closed.
    unmatched = set(article_indices) - used if anchors else set()
    output = [(pos[1], 1, i, line) for i, (line, pos) in enumerate(zip(lines, positions))]
    output.extend((y, 0, i, line) for i, (y, line) in enumerate(inserted))
    output.sort(key=lambda item: (item[0], item[1], item[2]))
    return "\n".join(item[3] for item in output), bool(unmatched)


def unreadable_article_pages(pages):
    bad = set()
    for page, lines in pages.items():
        if any(ARTICLE_PREFIX.match(line) and article_number(line) is None for line in lines):
            bad.add(page)
    return bad


def sequence_break_pages(pages, restarts=()):
    """Pages whose article numbers are not prev / prev+1 / 1 (a digit the layer got wrong).
    `restarts` = pages where a new law legitimately begins (first number there is accepted)."""
    bad, prev = set(), 0
    for p in sorted(pages):
        fresh = p in restarts
        for line in pages[p]:
            n = article_number(line) if ARTICLE_PREFIX.match(line) else None
            if n is None:
                continue
            n = int(n)
            if not fresh and n not in (prev, prev + 1) and n != 1:
                bad.add(p)
            fresh, prev = False, n
    return bad


def strip_running_lines(pages, share=0.5, edge=2, min_pages=5, extra=()):
    """Remove headers/footers: lines (digits ignored) that sit at the top/bottom of >= `share`
    of the pages. `extra` = user regexes for lines to drop everywhere. Returns what was removed."""
    removed = Counter()
    sig = lambda l: re.sub(r"\d+", "#", l)
    if len(pages) >= min_pages:
        seen = Counter()
        for lines in pages.values():
            seen.update({sig(l) for l in lines[:edge] + lines[-edge:]})
        running = {s for s, c in seen.items() if c / len(pages) >= share and len(s.split()) <= 8}
        for p, lines in pages.items():
            keep = []
            for i, l in enumerate(lines):
                at_edge = i < edge or i >= len(lines) - edge
                if at_edge and sig(l) in running:
                    removed[sig(l)] += 1
                else:
                    keep.append(l)
            pages[p] = keep
    drop = [re.compile(x) for x in extra]
    if drop:
        for p, lines in pages.items():
            keep = []
            for l in lines:
                if any(d.search(l) for d in drop):
                    removed[f"/{[d.pattern for d in drop if d.search(l)][0]}/"] += 1
                else:
                    keep.append(l)
            pages[p] = keep
    return removed


def check_numbering(pages, keyword, repair=False):
    """Lines that start with `keyword` + a number (e.g. 'مادة 12') should count 1, 2, 3 ...
    (same number again = a 'bis' article, number 1 = a new sequence starts).
    Reports unreadable or out-of-order numbers. With repair=True an UNREADABLE number
    (OCR garbage like 'مادة ه') is replaced by previous+1; out-of-order numbers are only reported."""
    line_re = re.compile(rf"^{re.escape(keyword)}\s*(.*)$")
    report, prev = [], 0
    for p in sorted(pages):
        for i, line in enumerate(pages[p]):
            m = line_re.match(line)
            if not m:
                continue
            rest = m.group(1)
            n = re.match(r"(\d+)\s*(.*)$", rest)
            if not n:
                new = f"{keyword} {prev + 1}"
                report.append(f"page {p}: unreadable number {line!r}" + (f" -> {new!r}" if repair else ""))
                if repair:
                    pages[p][i] = new
                    prev += 1
                continue
            num = int(n.group(1))
            if num in (prev, prev + 1) or num == 1:
                prev = num
            else:
                report.append(f"page {p}: out of order {line!r} (previous was {prev})")
                prev = num
    return report


# ------------------------------------------------------------------ OCR
def tessdata_dir(lang, tessdata=None):
    """Return a TESSDATA dir that has `lang`, downloading the model once if needed."""
    default = Path.home() / ".cache" / "extract_py" / "tessdata"
    for d in filter(None, [tessdata, os.environ.get("TESSDATA_PREFIX"), default]):
        if (Path(d) / f"{lang}.traineddata").exists():
            return str(d)
    try:
        langs = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    except FileNotFoundError:
        sys.exit("tesseract is not installed (apt install tesseract-ocr / brew install tesseract)")
    if lang in langs:
        return None                                        # installed system-wide
    target = Path(tessdata or Path.home() / ".cache" / "extract_py" / "tessdata")
    target.mkdir(parents=True, exist_ok=True)
    print(f"downloading OCR model '{lang}' -> {target}", file=sys.stderr)
    urllib.request.urlretrieve(TESSDATA_URL.format(lang=lang), target / f"{lang}.traineddata")
    return str(target)


def ocr_image(img, lang, psm, tessdata):
    env = dict(os.environ)
    if tessdata:
        env["TESSDATA_PREFIX"] = tessdata
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "page.png"
        img.convert("L").save(png)
        base = Path(tmp) / "out"
        command = ["tesseract", str(png), str(base), "-l", lang, "--psm", str(psm)]
        subprocess.run(command + ["txt"], check=True, capture_output=True, env=env)
        text = base.with_suffix(".txt").read_text(encoding="utf-8")

        # Tesseract installations differ in whether the TSV config writes a file.
        # Using stdout makes the TSV output location unambiguous.
        tsv_command = ["tesseract", str(png), "stdout", "-l", lang, "--psm", str(psm), "-c", "tessedit_create_tsv=1"]
        result = subprocess.run(
            tsv_command, check=True, capture_output=True, env=env,
            text=True, encoding="utf-8"
        )
        return text, result.stdout


def ocr_task(task):
    """Worker: OCR one page (cached on disk, so interrupted runs resume)."""
    src, idx, dpi, lang, psm, tessdata, cache = task
    cache_file = Path(cache) / f"{Path(src).stem}.p{idx + 1:04d}.{lang}.{dpi}.psm{psm}.txt"
    tsv_file = cache_file.with_suffix(".tsv")
    if cache_file.exists() and tsv_file.exists():
        cached_tsv = tsv_file.read_text(encoding="utf-8")
        if tsv_has_valid_header(cached_tsv):
            return idx, cache_file.read_text(encoding="utf-8"), cached_tsv
        # Old/invalid TSV cache: rerun OCR so coordinates are not silently trusted.
    if Path(src).suffix.lower() in IMAGE_EXTS:
        from PIL import Image
        img = Image.open(src)
    else:
        import pypdfium2 as pdfium
        img = pdfium.PdfDocument(str(src))[idx].render(scale=dpi / 72).to_pil()
    text, tsv = ocr_image(img, lang, psm, tessdata)
    cache_file.write_text(text, encoding="utf-8")
    tsv_file.write_text(tsv, encoding="utf-8")
    return idx, text, tsv


# ------------------------------------------------------------------ extraction
def parse_pages(spec, n):
    if not spec:
        return list(range(n))
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += range(int(a) - 1, min(int(b or a), n))
    return sorted(set(out))


def text_layer(src, idxs):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(src))
    return {i: doc[i].get_textpage().get_text_range() for i in idxs}


def extract_file(src, a):
    """Return page text, extraction method, and pages with ambiguous article alignment."""
    src = Path(src)
    if src.suffix.lower() in IMAGE_EXTS:
        idxs, layer, layer_anchors = [0], {0: ""}, {0: []}
    else:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(src))
        idxs = parse_pages(a.pages, len(doc))
        layer, layer_anchors = {}, {}
        for i in idxs:
            page = doc[i]
            textpage = page.get_textpage()
            layer[i] = textpage.get_text_range()
            layer_anchors[i] = article_anchors(textpage, page.get_size()[1])

    # decide per page: text layer or OCR
    need_ocr = {}
    for i in idxs:
        t = layer[i]
        chars = len(re.sub(r"\s", "", t))
        hits = corruption_hits(t) if a.arabic_clean else 0
        if a.mode == "ocr" or chars < a.min_chars:
            need_ocr[i] = "no text layer" if chars < a.min_chars else "forced"
        elif a.mode == "auto" and hits >= a.max_corruption:
            need_ocr[i] = f"corrupted text layer ({hits} signs)"
    # a file with many bad pages is OCR'd as a whole, for consistency
    if a.mode == "auto" and len(need_ocr) >= a.whole_file_share * len(idxs):
        for i in idxs:
            need_ocr.setdefault(i, "file mostly needs OCR")

    raw = {i: layer[i] for i in idxs if i not in need_ocr}
    method = {i: "text" for i in raw}
    article_alignment_issues = set()
    if need_ocr:
        tess = tessdata_dir(a.lang, a.tessdata)
        Path(a.cache).mkdir(parents=True, exist_ok=True)
        tasks = [(str(src), i, a.dpi, a.lang, a.psm, tess, a.cache) for i in sorted(need_ocr)]
        print(f"{src.name}: OCR on {len(tasks)}/{len(idxs)} pages "
              f"({Counter(need_ocr.values()).most_common(1)[0][0]})", file=sys.stderr)
        with ProcessPoolExecutor(a.workers) as ex:
            for n, (i, text, tsv) in enumerate(ex.map(ocr_task, tasks), 1):
                layer_numbers = [article_number(line) for line in clean_lines(layer[i])
                                 if article_number(line) is not None]
                anchors = layer_anchors.get(i, [])
                if [number for _, number in anchors] != layer_numbers:
                    article_alignment_issues.add(i + 1)
                text, uncertain = merge_article_numbers(text, tsv, anchors, rtl="ara" in a.lang.lower(), tol=a.align_tol)
                if uncertain:
                    article_alignment_issues.add(i + 1)
                raw[i], method[i] = text, "ocr"
                print(f"  ocr {n}/{len(tasks)}", end="\r", file=sys.stderr, flush=True)
        print(file=sys.stderr)
    return ({i + 1: raw[i] for i in sorted(raw)},
            {i + 1: method[i] for i in sorted(method)}, article_alignment_issues)


def similarity(a_text, b_text):
    def norm(t):
        t = re.sub(r"=== .*? ===", " ", t)
        t = re.sub(r"[^\u0621-\u064a\w\s]|\d|_", "", t)
        t = re.sub("[أإآ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
        return t.split()
    x, y = norm(a_text), norm(b_text)
    return len(x), len(y), difflib.SequenceMatcher(None, x, y, autojunk=False).ratio()


def split_marked_pages(text):
    pages, current = {}, None
    marker = re.compile(r"^=== صفحة (\d+) ===\s*$")
    for line in text.splitlines():
        m = marker.match(line.strip())
        if m:
            current = int(m.group(1))
            pages[current] = []
        elif current is not None:
            pages[current].append(line)
    return pages


def compare_by_page(actual_text, reference_text):
    actual = split_marked_pages(actual_text)
    reference = split_marked_pages(reference_text)
    page_ids = sorted(set(actual) | set(reference))
    scores = []
    for page in page_ids:
        a_text = "\n".join(actual.get(page, []))
        r_text = "\n".join(reference.get(page, []))
        scores.append(similarity(a_text, r_text)[2] if page in actual and page in reference else 0.0)

    def articles(by_page):
        return {page: [article_number(line) for line in by_page[page] if ARTICLE_PREFIX.match(line)]
                for page in by_page}

    got, want = articles(actual), articles(reference)   # per page, so one extra/missing line can't shift the rest
    exact = sum(x == y for p in want for x, y in zip(got.get(p, []), want[p]))
    return (len(actual), len(reference), (sum(scores) / len(scores) if scores else 0.0), exact,
            sum(map(len, want.values())), got == want)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="PDF or image files")
    ap.add_argument("-o", "--out-dir", default="extracted", help="output folder (default: extracted/)")
    ap.add_argument("--pages", help="e.g. 1-10 or 3,5,8-9 (default: all)")
    ap.add_argument("--mode", choices=["auto", "text", "ocr"], default="auto",
                    help="auto: choose per page | text: only the text layer | ocr: always OCR")
    ap.add_argument("--lang", default="ara", help="Tesseract language (default: ara; e.g. eng, ara+eng)")
    ap.add_argument("--dpi", type=int, default=300)
    ap.add_argument("--psm", type=int, default=6, help="Tesseract page segmentation mode")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--tessdata", help="folder with <lang>.traineddata (default: auto-download)")
    ap.add_argument("--cache", default=None, help="OCR cache folder (default: <out-dir>/.ocr_cache)")
    ap.add_argument("--min-chars", type=int, default=20, help="fewer chars on a page = no text layer")
    ap.add_argument("--max-corruption", type=int, default=2,
                    help="corruption signs on a page above which the text layer is not trusted")
    ap.add_argument("--whole-file-share", type=float, default=0.4,
                    help="if this share of pages needs OCR, OCR the whole file")
    ap.add_argument("--no-arabic-clean", dest="arabic_clean", action="store_false",
                    help="skip Arabic-specific cleaning/corruption checks (use for other languages)")
    ap.add_argument("--page-marker", default="=== صفحة {n} ===", help='marker line; "" = none')
    ap.add_argument("--no-strip-running", action="store_true", help="keep repeated headers/footers")
    ap.add_argument("--drop-lines", action="append", default=[], metavar="REGEX",
                    help="drop every line matching REGEX (repeatable)")
    ap.add_argument("--check-numbering", metavar="WORD",
                    help="check that lines like 'WORD 12' are numbered 1,2,3... (e.g. مادة, Article)")
    ap.add_argument("--repair-numbering", action="store_true",
                    help="with --check-numbering: fix unreadable numbers as previous+1")
    ap.add_argument("--compare", metavar="REF.txt", help="compare word similarity and article numbers page by page")
    ap.add_argument("--allow-unreadable-articles", action="store_true",
                    help="write output and exit successfully even if article numbers remain unreadable/unmatched")
    ap.add_argument("--restarts", default="", metavar="PAGES",
                    help="output pages where a new law starts and numbering legitimately restarts, e.g. 38,52")
    ap.add_argument("--align-tol", type=float, default=0.018,
                    help="max page-height distance between a text-layer and an OCR heading (default 0.018)")
    ap.add_argument("--expect-articles", type=int, metavar="N",
                    help="fail if the number of article lines found is not N")
    a = ap.parse_args()
    a.restarts = {int(x) for x in a.restarts.split(",") if x.strip()}

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    a.cache = a.cache or str(out_dir / ".ocr_cache")

    failed = False
    for src in a.inputs:
        raw, method, alignment_issues = extract_file(src, a)
        pages = {p: clean_lines(t, a.arabic_clean) for p, t in raw.items()}
        removed = {}
        if not a.no_strip_running:
            removed = strip_running_lines(pages, extra=a.drop_lines)
        elif a.drop_lines:
            removed = strip_running_lines(pages, share=2, extra=a.drop_lines)   # share>1 -> only --drop-lines
        report = check_numbering(pages, a.check_numbering, a.repair_numbering) if a.check_numbering else []
        bad_article_pages = unreadable_article_pages(pages) | alignment_issues | sequence_break_pages(pages, a.restarts)

        n_art = sum(bool(ARTICLE_PREFIX.match(l)) for ls in pages.values() for l in ls)
        if a.expect_articles is not None and n_art != a.expect_articles:
            print(f"  expected {a.expect_articles} article lines, found {n_art}", file=sys.stderr)
            failed |= not a.allow_unreadable_articles

        out = out_dir / f"{Path(src).stem}.txt"
        with open(out, "w", encoding="utf-8") as fh:
            for p in sorted(pages):
                if a.page_marker:
                    fh.write(a.page_marker.format(n=p) + "\n")
                fh.write("\n".join(pages[p]) + "\n\n")

        n_ocr = sum(m == "ocr" for m in method.values())
        words = sum(len(l.split()) for ls in pages.values() for l in ls)
        print(f"{Path(src).name} -> {out}  | {len(pages)} pages ({n_ocr} OCR, {len(pages) - n_ocr} text layer), {words} words")
        if removed:
            print("  removed running lines:", dict(removed))
        for r in report:
            print("  numbering:", r)
        if bad_article_pages:
            print("  unreadable/unmatched مادة numbers on pages:",
                  ", ".join(map(str, sorted(bad_article_pages))), file=sys.stderr)
            if not a.allow_unreadable_articles:
                failed = True
        if a.compare:
            got_pages, ref_pages, page_sim, matched, total, same = compare_by_page(
                out.read_text(encoding="utf-8"), Path(a.compare).read_text(encoding="utf-8"))
            print(f"  compare: pages={got_pages}/{ref_pages}; page_word_similarity={page_sim:.3f}; "
                  f"article_numbers={matched}/{total}; article_list_exact={int(same)}")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
