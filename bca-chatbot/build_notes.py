"""Turn notes_src/sem<N>/*.html (content fragments) into printable PDFs with Microsoft Edge.

Usage:  python build_notes.py            (builds every semester found in notes_src)
        python build_notes.py 1          (only semester 1)

Each fragment file starts with a metadata comment:
  <!-- {"code": "CC101", "subject": "Mathematics Foundation to Computer Science - I", "order": 1} -->
followed by HTML using the classes in NOTES_CSS (see notes_src/FORMAT.md).

Output: static/notes/sem<N>/<NN>_<Subject>.pdf, a combined static/notes/sem<N>/Semester_<N>_All_Subjects.pdf,
and notes.json (index used by the chatbot's Notes card).
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).parent
SRC = BASE / "notes_src"
OUT = BASE / "static" / "notes"
EDGE = next((p for p in [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
] if p.exists()), None)
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}

NOTES_CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", "Nirmala UI", Arial, sans-serif; font-size: 10.8pt; line-height: 1.5; color: #1d1d1f; margin: 0; }
h1, h2, h3, h4 { font-family: Georgia, "Times New Roman", serif; color: #12213f; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; text-align: center; page-break-after: always; border: 3px double #2f4b8f; padding: 20mm; }
.cover .uni { font-size: 12pt; letter-spacing: .08em; text-transform: uppercase; color: #2f4b8f; }
.cover h1 { font-size: 26pt; margin: 14mm 0 4mm; }
.cover .code { font-size: 13pt; color: #555; }
.cover .what { margin-top: 14mm; font-size: 12pt; }
.cover .note { margin-top: 18mm; font-size: 9pt; color: #666; }
.toc { page-break-after: always; }
.toc li { margin: 2px 0; }
h2 { font-size: 16pt; border-bottom: 2px solid #2f4b8f; padding-bottom: 3px; margin: 0 0 10px; page-break-before: always; }
h2.first { page-break-before: avoid; }
h3 { font-size: 12.5pt; margin: 16px 0 6px; padding: 6px 10px; background: #eef2fb; border-left: 4px solid #2f4b8f; border-radius: 3px; page-break-after: avoid; }
h4 { font-size: 10.5pt; margin: 10px 0 3px; color: #2f4b8f; text-transform: uppercase; letter-spacing: .04em; page-break-after: avoid; }
p { margin: 3px 0 6px; }
ul, ol { margin: 3px 0 6px 0; padding-left: 20px; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 10px; font-size: 9.8pt; page-break-inside: avoid; }
th, td { border: 1px solid #b9c3d8; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #e3e9f6; }
.qa { page-break-inside: auto; margin-bottom: 14px; }
.tag { display: inline-block; font: 600 8pt "Segoe UI", sans-serif; background: #fff; border: 1px solid #9aa9c9; color: #2f4b8f; border-radius: 9px; padding: 0 6px; margin-left: 4px; vertical-align: middle; }
.imp { color: #c0392b; font-size: 10pt; margin-left: 4px; }
.key { background: #fff8e1; border-left: 4px solid #f0b400; padding: 6px 10px; margin: 8px 0; page-break-inside: avoid; }
.formula { font-family: "Cambria Math", Cambria, Georgia, serif; background: #f6f7f9; padding: 4px 10px; margin: 6px 0; display: block; }
pre, code { font-family: Consolas, "Courier New", monospace; font-size: 9.3pt; }
pre { background: #f6f7f9; border: 1px solid #dde2ea; border-radius: 4px; padding: 6px 9px; white-space: pre-wrap; page-break-inside: avoid; }
figure { margin: 8px auto; text-align: center; page-break-inside: avoid; }
figure svg { max-width: 100%; height: auto; }
figcaption { font-size: 9pt; color: #555; font-style: italic; margin-top: 2px; }
.footer-note { font-size: 8.5pt; color: #777; margin-top: 16px; border-top: 1px solid #ddd; padding-top: 4px; }
"""


def slug(text):
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:60]


def read_fragment(path: Path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"\s*<!--\s*(\{.*?\})\s*-->", text, re.S)
    meta = json.loads(m.group(1)) if m else {"subject": path.stem, "order": 99}
    body = text[m.end():] if m else text
    return meta, body


def page_html(title, sections):
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title>
<style>{NOTES_CSS}</style></head><body>{''.join(sections)}</body></html>"""


def cover(sem, meta):
    return f"""<section class="cover">
  <div class="uni">Soban Singh Jeena University, Almora · BCA (NEP 2025-26 Syllabus)</div>
  <h1>{meta['subject']}</h1>
  <div class="code">{meta.get('code', '')} · Semester {ROMAN.get(sem, sem)}</div>
  <div class="what">Important Questions with Answers · Previous Paper Analysis · Unit-wise Revision Notes</div>
  <div class="note">Prepared for BCA Help Desk students. Answers follow the exam pattern: Introduction → Definition →
  Explanation → Examples / Diagram → Conclusion. Always check with your teacher and the official syllabus.</div>
</section>"""


def print_pdf(html: str, out_pdf: Path):
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "notes.html"
        src.write_text(html, encoding="utf-8")
        subprocess.run([
            str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run",
            f"--user-data-dir={Path(tmp) / 'profile'}",
            "--no-pdf-header-footer", "--print-to-pdf-no-header",
            f"--print-to-pdf={out_pdf}", src.as_uri(),
        ], check=True, capture_output=True, timeout=180)
    if not out_pdf.exists():
        raise RuntimeError(f"Edge did not create {out_pdf}")


def build_semester(sem: int, index: list):
    folder = SRC / f"sem{sem}"
    frags = sorted((read_fragment(p) + (p,) for p in folder.glob("*.html")), key=lambda t: t[0].get("order", 99))
    if not frags:
        return
    all_sections = []
    for meta, body, path in frags:
        name = f"{meta.get('order', 99):02d}_{slug(meta['subject'])}.pdf"
        out = OUT / f"sem{sem}" / name
        print_pdf(page_html(meta["subject"], [cover(sem, meta), body]), out)
        index.append({"semester": sem, "subject": meta["subject"], "code": meta.get("code", ""),
                      "url": f"/static/notes/sem{sem}/{name}", "kb": out.stat().st_size // 1024})
        all_sections += [cover(sem, meta), body]
        print(f"  sem{sem}: {name} ({out.stat().st_size // 1024} KB)")
    combined = OUT / f"sem{sem}" / f"Semester_{sem}_All_Subjects.pdf"
    print_pdf(page_html(f"BCA Semester {ROMAN.get(sem, sem)} Notes", all_sections), combined)
    index.append({"semester": sem, "subject": "All subjects (one PDF)", "code": "", "all": True,
                  "url": f"/static/notes/sem{sem}/{combined.name}", "kb": combined.stat().st_size // 1024})
    print(f"  sem{sem}: {combined.name} ({combined.stat().st_size // 1024} KB)")


def main():
    if not EDGE:
        sys.exit("Microsoft Edge not found — needed to print the PDFs.")
    only = {int(a) for a in sys.argv[1:]}
    idx_path = BASE / "notes.json"
    index = json.loads(idx_path.read_text(encoding="utf-8")).get("notes", []) if idx_path.exists() else []
    sems = sorted(int(p.name[3:]) for p in SRC.glob("sem*") if p.is_dir() and p.name[3:].isdigit())
    for sem in sems:
        if only and sem not in only:
            continue
        index = [n for n in index if n["semester"] != sem]
        build_semester(sem, index)
    index.sort(key=lambda n: (n["semester"], n.get("all", False), n["url"]))
    idx_path.write_text(json.dumps({"notes": index}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"notes.json: {len(index)} entries")


if __name__ == "__main__":
    main()
