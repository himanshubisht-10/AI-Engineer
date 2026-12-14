"""Split compiled question-paper PDFs into one PDF per subject and rebuild papers.json.

Usage:
  python split_papers.py <papers_index.json> <downloads_dir> <splits1.json> [<splits2.json> ...]

- papers_index.json : Drive index (files with syllabus/semester/year/session/subject/url/title/path)
- downloads_dir     : folder holding the downloaded compiled PDFs (same file titles as on Drive)
- splitsN.json      : {"<file>.pdf": {"papers": [{"start","end","subject","paper_no","code",...}]}}

Output: static/papers/sem<N>/<session>/<NN>_<subject>.pdf, papers.json, and the
"Previous Year Question Papers (Available)" section in bca_info.md (via build_papers).
"""

import json
import re
import sys
from pathlib import Path

import pypdf

import build_papers

BASE = Path(__file__).parent
OUT = BASE / "static" / "papers"


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:60] or "paper"


def compress(path: Path, max_side=1700, quality=62):
    """Rebuild a scanned PDF from its page images: resized, grayscale JPEG. Keeps it only if smaller."""
    from io import BytesIO
    from PIL import Image
    reader = pypdf.PdfReader(str(path))
    pages = []
    for page in reader.pages:
        imgs = list(page.images)
        if not imgs:
            return  # not a pure scan; leave untouched
        im = max((x.image for x in imgs), key=lambda m: m.size[0] * m.size[1]).convert("L")
        im.thumbnail((max_side, max_side))
        pages.append(im)
    buf = BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:], quality=quality, resolution=150)
    if buf.tell() < path.stat().st_size:
        path.write_bytes(buf.getvalue())


def session_of(f) -> str:
    if f.get("session"):
        return f["session"]
    return str(f["year"]) if f.get("year") else "unknown"


def main(index_path, dl_dir, split_paths):
    index = json.loads(Path(index_path).read_text(encoding="utf-8"))["files"]
    splits = {}
    for sp in split_paths:
        splits.update(json.loads(Path(sp).read_text(encoding="utf-8")))

    entries, seen = [], set()

    def add(e):
        key = (e["syllabus"], e["semester"], e["session"], e["subject"].lower(), e.get("full", False))
        if key in seen:
            return
        seen.add(key)
        entries.append(e)

    # Prefer the main semester folders over Old_Papers_External duplicates.
    index.sort(key=lambda f: ("Old_Papers_External" in f["path"], f["path"], f["title"]))
    for f in index:
        if "Large_Size" in f["path"]:
            continue  # very large duplicate scans of regular files
        sem, sess = f.get("semester"), session_of(f)
        base = {"syllabus": f["syllabus"], "semester": sem, "year": f.get("year"), "session": sess, "kind": f.get("kind", "external")}
        is_compiled = "compiled" in (f.get("subject") or "")

        if not is_compiled:
            add({**base, "subject": f["subject"], "url": f["url"]})
            continue

        # Always offer the full original PDF too.
        add({**base, "subject": "All subjects (full PDF)", "url": f["url"], "full": True})

        plan = splits.get(f["title"])
        src = Path(dl_dir) / f["title"]
        if not plan or not src.exists():
            print(f"  ! no split plan or file for {f['title']} — kept as full PDF only")
            continue
        reader = pypdf.PdfReader(str(src))
        n_pages = len(reader.pages)
        folder = OUT / f"sem{sem or 0}" / slug(sess)
        folder.mkdir(parents=True, exist_ok=True)
        for i, p in enumerate(plan.get("papers", []), 1):
            if p.get("duplicate"):
                continue
            start, end = int(p["start"]), min(int(p["end"]), n_pages)
            if not (1 <= start <= end):
                print(f"  ! bad page range {start}-{end} in {f['title']}")
                continue
            subject = (p.get("subject") or f"Paper {p.get('paper_no', i)}").strip()
            writer = pypdf.PdfWriter()
            for k in range(start - 1, end):
                writer.add_page(reader.pages[k])
            name = f"{i:02d}_{slug(subject)}.pdf"
            with open(folder / name, "wb") as fh:
                writer.write(fh)
            compress(folder / name)
            sess_e = base["session"]
            year_e = base["year"]
            if p.get("year"):  # multi-year file (e.g. 2012–2016)
                year_e, sess_e = int(p["year"]), str(p["year"])
            add({**base, "year": year_e, "session": sess_e, "subject": subject,
                 "url": f"/static/papers/{folder.relative_to(OUT).as_posix()}/{name}",
                 "pages": end - start + 1, "inferred": bool(p.get("inferred"))})
        print(f"  {f['title']}: {sum(1 for p in plan.get('papers', []) if not p.get('duplicate'))} subject PDFs")

    build_papers.write_outputs(entries)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
