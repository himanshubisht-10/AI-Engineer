"""Write papers.json and the "Previous Year Question Papers (Available)" section of bca_info.md.

Normally called by split_papers.py. Each entry:
  {syllabus, semester, year, session, subject, kind, url, full?, pages?, inferred?}
"""

import json
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).parent
FOLDER_URL = "https://drive.google.com/drive/folders/1MOHODr70v5DvKumFAKpRoHXPp7VLiJGS"
SECTION = "## Previous Year Question Papers (Available)"
ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII"}


def write_outputs(entries):
    entries.sort(key=lambda p: (p["semester"] or 99, -(p["year"] or 0), p.get("full", False), p["subject"]))
    (BASE / "papers.json").write_text(
        json.dumps({"folder": FOLDER_URL, "papers": entries}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    # Short summary for the chatbot's knowledge base (links are shown by the app's finder card).
    by_sem = defaultdict(lambda: defaultdict(set))
    for p in entries:
        if p["semester"] and not p.get("full"):
            by_sem[p["semester"]][p["session"]].add(p["subject"])
    lines = [
        SECTION,
        f"- All previous year papers are in the BCA Learning Resources Google Drive folder: {FOLDER_URL}",
        "- In the chat, the Question Paper finder card lets students pick semester → year (exam session) → subject and open that subject's paper as a PDF. A full PDF with all subjects of that semester is also offered.",
        "- Exam session '2024-25' means the paper printed as 'Examination-2024-2025'.",
        "- New-syllabus (SSJU 2025-26) papers so far exist only for Semester I and II of session 2025-26; all other papers (including Semesters III–VI of 2025-26) follow the old syllabus, so some subjects differ from the new syllabus.",
    ]
    for sem in sorted(by_sem):
        lines.append(f"- Semester {ROMAN.get(sem, sem)}:")
        for sess in sorted(by_sem[sem], reverse=True):
            lines.append(f"  - {sess}: " + "; ".join(sorted(by_sem[sem][sess])))
    section = "\n".join(lines) + "\n"

    kb_path = BASE / "bca_info.md"
    kb = kb_path.read_text(encoding="utf-8")
    if SECTION in kb:
        start = kb.index(SECTION)
        nxt = kb.find("\n## ", start + len(SECTION))
        kb = kb[:start] + section + ("\n" + kb[nxt + 1:] if nxt != -1 else "")
    else:
        i = kb.index("## Internal Exam")
        kb = kb[:i] + section + "\n" + kb[i:]
    kb_path.write_text(kb, encoding="utf-8")
    subjects = sum(1 for p in entries if not p.get("full"))
    print(f"papers.json: {len(entries)} entries ({subjects} subject papers); knowledge base updated.")
