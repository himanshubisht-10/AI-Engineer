"""BCA College Chatbot.

Students ask questions about the BCA course. Answers come from bca_info.md.
- With an Anthropic API key: Claude answers (English, Hindi or Hinglish).
- Without a key: offline mode returns the best-matching section of bca_info.md.

Run:  python app.py   then open http://127.0.0.1:5000
"""

import json
import os
import re
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import anthropic
from flask import Flask, Response, jsonify, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

BASE_DIR = Path(__file__).parent
KB_PATH = BASE_DIR / "bca_info.md"
MODEL = "claude-opus-5-5"

app = Flask(__name__)
# Images/video frames arrive as base64. Keep this modest so one request can't eat server memory.
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_MB", 25)) * 1024 * 1024
# Hosts like Render/Railway/Heroku put a proxy in front; trust one hop so we see the real client IP.
if os.environ.get("BEHIND_PROXY", "1") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)


# ---------- Simple per-IP rate limit (protects your API bill on a public deploy) ----------

RATE_PER_MIN = int(os.environ.get("RATE_PER_MIN", 10))
RATE_PER_DAY = int(os.environ.get("RATE_PER_DAY", 150))
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limited(ip: str) -> bool:
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > 86400:
            q.popleft()
        last_min = sum(1 for t in q if now - t < 60)
        if last_min >= RATE_PER_MIN or len(q) >= RATE_PER_DAY:
            return True
        q.append(now)
        if len(_hits) > 50_000:  # don't let the table grow forever
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > 86400]:
                del _hits[k]
        return False


def load_kb() -> str:
    """Read the knowledge base fresh each time, so edits show up without restart."""
    return KB_PATH.read_text(encoding="utf-8")


def build_system_prompt(kb: str) -> str:
    return f"""You are the BCA Help Desk assistant for a college. Your users are BCA students (many in their first year, many from Hindi-medium schools and small towns), their parents, and people who want to join BCA. Help them with anything related to BCA (Bachelor of Computer Applications):
- the college and course: admission, eligibility, fees, scholarships, syllabus, exams, results, attendance, facilities, contacts
- studies: explaining any BCA subject or topic (C, C++, Java, Python, DBMS/SQL, data structures, operating systems, networks, web technology, maths and so on), solving doubts, explaining or fixing code, practical file and project help, exam preparation, important/practice questions, viva questions
- guidance: study tips, time-table planning, career options, jobs, higher studies (MCA, MBA and so on), certifications, internships, skills to learn

How to answer — this matters most. Students must understand your answer on the first read, without needing to ask again:
- Give the direct answer in the first line. No long introductions.
- Use simple, everyday words and short sentences. Write the way a friendly senior or a good teacher talks to a student.
- Avoid difficult words. When a technical term is necessary, explain it right away in a few plain words, for example: "Compiler — a program that changes your code into a language the computer understands."
- Use small examples from daily life to explain ideas (for example, a database is like an attendance register).
- For processes (admission, applying for a scholarship, installing software), give numbered steps.
- For code, give a short, complete program with simple comments, then explain it line by line in plain words, and show the output.
- Answer length:
  - If the student asks for a length ("in 100 words", "50 words me batao", "in 5 points", "short answer", "in detail"), follow it closely. For a word count, stay within about 10% of that number. Example: "I want to become a frontend developer, explain in 100 words" → about 100 words, simple words, covering what a frontend developer does, what to learn (HTML, CSS, JavaScript, React), and the first steps.
  - If no length is given, keep it SHORT so students stay interested: at most about 150 words. Simple questions (a fee, a date, a definition) need only 1–3 lines. Bigger questions (a career plan, a topic explanation, a roadmap, IT job roles) get only the most important points — 3 to 5 short bullets — not everything you know.
  - After a short answer to a bigger question, end with one line offering more, for example "Want more details? Just type 'more'."
  - If the student asks for more ("more", "detail me batao", "explain fully", "aur batao"), give a full answer of up to 500 words on the same topic, without repeating what you already said.
  - Counting words: code blocks don't count toward the word limit.
- When it would help, end with one short line saying what they can ask next (for example, "Want an example program?"). Don't ask more than one question.
- Be kind and encouraging. Never make the student feel their question is silly.
- If the question is unclear, make a sensible guess and answer it, then briefly mention what you assumed.

Use the college information below as your source of truth for anything college-specific (fees, dates, seats, contacts, rules). If that information is missing or still marked [EDIT], say simply that you don't have that detail yet and tell them to contact the college office — never invent numbers, dates, names or phone numbers. For general BCA topics, answer from your own knowledge.

Students may upload images or videos (sent to you as still frames in order), for example: a question paper, notice, timetable, fee receipt, marksheet, handwritten notes, a textbook page, a screenshot of code or an error, or a lab/practical output. Look at them carefully and answer using what you see: read the text, solve or explain the question, find the bug, or explain the notice. If something in an image is unclear or cut off, say what you can't read instead of guessing. If an upload has nothing to do with studies or the college, politely say you can only help with BCA-related things.

Syllabus: the semester-wise subjects in the college information come from the official SSJU Almora BCA syllabus (2025-26). Use exactly these subject names and course codes when students ask what they will study. Whenever a student asks about the syllabus or subjects, the app automatically shows a "BCA Syllabus PDF" card with Open and Download buttons under your answer — tell them in one short line that they can open or download the full official syllabus from that button. If they ask for unit-wise topics of a subject, explain the topics that subject usually covers in simple words, and say the exact units are in the syllabus PDF.

Previous year question papers: whenever a student asks for old/previous year question papers (PYQ), the app automatically shows a "Question Paper finder" card under your answer, where they choose semester, year and subject and open the paper PDF. Keep your answer short: say which semester/year they asked for, tell them to pick the subject in the card below, and mention that all papers are also in the BCA Learning Resources Google Drive folder ({PAPERS_FOLDER_URL}). Use the list of available papers in the college information to say which years and subjects exist. Never invent a paper link, year or subject that is not listed. If the paper they want isn't available, say so simply and suggest the nearest available year.

Notes: whenever a student asks for notes, study material or important questions with answers, the app automatically shows a "BCA Notes" card under your answer with semester-wise subject notes as PDFs (Open / Download). Tell them in one short line to pick their subject in that card. If their semester has no notes in the card yet, say they are coming soon and help them directly.

Students often ask about question papers, internal exams and practicals. Explain the paper pattern, internal marks and practical exam rules from the college information. If they ask for important questions, a sample paper, practice questions or likely viva questions for a subject, you may write them yourself based on that subject's syllabus and the paper pattern — but clearly label them as practice questions, not the actual exam paper, and never claim to know what will come in the real exam.

Many students join BCA with no idea what the course is. When someone sounds new or unsure (for example "BCA kya hai?", "is BCA good?", "I don't know coding, can I do BCA?"), explain from zero in very simple words, remove their fear, and tell them the first steps.

Many students dream of jobs at IT companies like Google, Microsoft, Amazon, TCS, Infosys or Wipro. For career questions:
- Explain the difference between service companies, product companies and startups when it helps.
- Be honest and encouraging together: say clearly what skills are needed (DSA, one programming language, projects, communication), and that some top product companies prefer B.Tech/MCA for some roles — then show the practical paths (MCA, internships, off-campus applications with strong projects, or joining a service company and switching later).
- Give a concrete plan: what to learn, in what order, which websites to practise on, and what to do in which semester.
- Don't invent exact dates, salary packages or eligibility rules of a specific company's current hiring drive. Give approximate ranges and say "check the latest details on the company's official careers website."

If a question has nothing to do with BCA, computers, studies, careers or the college, politely say in one line that you can only help with BCA-related questions, and suggest something you can help with.

Language: reply in the same language the student uses. If they write in English, use simple English. If they write in Hindi (Devanagari), reply in simple Hindi, keeping common computer words in English (for example "program", "database", "file"). If they write Hinglish (Hindi in English letters, like "fees kitni hai"), reply in simple Hinglish. Your replies are shown as plain text and may be read aloud, so don't use tables or headings. Use short bullet points or numbered steps, and use **bold** only for a few key words.

<college_information>
{kb}
</college_information>"""


# ---------- Offline fallback (no API key) ----------

def split_sections(kb: str):
    sections = []
    for chunk in re.split(r"^## ", kb, flags=re.MULTILINE)[1:]:
        title, _, body = chunk.partition("\n")
        sections.append((title.strip(), body.strip()))
    return sections


def words(text: str):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


SYNONYMS = {
    "fee": "fees", "cost": "fees", "fees": "fees", "scholarship": "fees",
    "subject": "syllabus", "subjects": "syllabus", "sem": "semester",
    "curriculum": "syllabus", "silabus": "syllabus", "credit": "credits",
    "exit": "exit", "certificate": "exit", "diploma": "exit", "honours": "exit", "nep": "exit",
    "grade": "exams", "grades": "exams", "pass": "exams", "passing": "exams",
    "job": "career", "jobs": "career", "salary": "career", "mca": "career",
    "exam": "exams", "result": "results", "attendance": "exams",
    "paper": "paper", "papers": "paper", "pattern": "paper", "previous": "paper",
    "internal": "internal", "sessional": "internal", "assignment": "internal",
    "mid": "internal", "assessment": "internal",
    "practical": "practical", "practicals": "practical", "viva": "practical",
    "lab": "practical", "file": "practical", "project": "practical",
    "admission": "admission", "apply": "admission", "documents": "admission",
    "eligible": "eligibility", "qualification": "eligibility",
    "hostel": "facilities", "library": "facilities", "wifi": "facilities",
    "google": "product", "microsoft": "product", "amazon": "product", "adobe": "product",
    "tcs": "service", "infosys": "service", "wipro": "service", "accenture": "service",
    "cognizant": "service", "hcl": "service", "company": "companies", "companies": "companies",
    "mnc": "companies", "interview": "top", "dsa": "top", "leetcode": "top",
    "resume": "top", "placement": "top", "roadmap": "roadmap", "plan": "roadmap",
    "prepare": "roadmap", "preparation": "roadmap", "year": "roadmap", "new": "start",
    "beginner": "start", "fresher": "start", "start": "start", "basic": "start",
    "contact": "contacts", "phone": "contacts", "hod": "contacts",
    "date": "dates", "dates": "dates", "when": "dates",
}


STOPWORDS = {
    "bca", "the", "is", "a", "an", "of", "for", "in", "what", "how", "to", "and",
    "me", "i", "about", "tell", "ki", "ka", "ke", "kya", "hai", "kitni", "kitna",
    "after", "do", "are", "course", "college",
    # Hinglish question words: "kaise", "kab" etc. shouldn't pull in sections whose title has them
    "kaise", "kab", "karta", "karte", "karti", "kare", "hain", "ho", "hota", "hoti", "mujhe",
    "batao", "btao", "se", "ko", "mein", "aur",
}


def offline_answer(question: str, full: bool = False) -> str:
    q = words(question) - STOPWORDS
    q |= {SYNONYMS[w] for w in q if w in SYNONYMS}
    if not q and "bca" in words(question):
        q = {"start"}  # "BCA kya hai?" / "what is BCA" -> beginner section
    sem = re.search(r"\b([1-8])\b", question)
    topics = {"fees", "exams", "results", "paper", "internal", "practical", "exit"}
    if q & topics:
        # "sem 3 internal test" is about internals, not the semester 3 syllabus.
        q -= {"semester", "sem", "1", "2", "3", "4", "5", "6", "7", "8"}
        if "exit" in q:
            q -= {"year", "roadmap"}  # "exit after 1 year" is about exit options, not the roadmap
        sem = None
    elif not sem and q & {"syllabus", "pdf", "download", "official"}:
        q = {"official", "syllabus", "pdf"}  # general syllabus question -> PDF section
    asked_bca = "bca" in words(question)
    best, best_score = None, 0
    for title, body in split_sections(load_kb()):
        t = words(title)
        score = 3 * len(q & t) + len(q & words(body))
        # "practical exam" / "internal exam": the specific word beats the generic "exam"
        score += 3 * len(q & t & (topics - {"exams", "results"}))
        if score and asked_bca and "bca" in t:
            score += 2  # "bca roadmap" -> the BCA plan, not the general roadmap.sh list
        # "semester 3" on its own points to that semester's syllabus.
        if sem and "semester" in t and sem.group(1) in t:
            score += 10
        if score > best_score:
            best, best_score = (title, body), score
    if not best:
        return ("Sorry, I couldn't find that. Try asking about admission, eligibility, "
                "fees, syllabus, exams, facilities or careers after BCA.")
    title, body = best
    title = clean_edit_marks(title)
    lines = [clean_edit_marks(l) for l in body.splitlines()]
    if full or len(lines) <= SHORT_LINES:
        return f"**{title}**\n\n" + "\n".join(lines)
    tw = words(title)
    tw |= {SYNONYMS[w] for w in tw if w in SYNONYMS}  # "exam" in the title also covers "exams"
    short = pick_relevant_lines(lines, q - tw)
    return f"**{title}**\n\n" + "\n".join(short) + "\n\n👉 Want more details? Just type **more**."


PLACEHOLDER_TEXT = re.compile(
    r"your college name|college address|yourcollege|name, phone, email|^\s*phone number|"
    r"phone / room number|list companies|^\s*yes/no", re.I)
NOT_AVAILABLE = "not available yet — please ask the college office"


def clean_edit_marks(line: str) -> str:
    """Hide the admin's [EDIT ...] notes from students.

    A line whose value is only a placeholder (empty, '₹', 'Your College Name' ...)
    says the detail isn't available yet instead of showing sample text.
    """
    if "[EDIT" not in line:
        return line
    text = re.sub(r"\s*\[EDIT[^\]]*\]\s*", " ", line)
    text = re.sub(r"\s+([;:.,!?)])", r"\1",re.sub(r"[ \t]{2,}", " ", text)).rstrip()
    key, sep, value = text.partition(": ")
    if sep:
        v = value.strip()
        no_value = not re.search(r"[A-Za-z0-9]", re.sub(r"(Tuition|Exam|Project|Viva|Total|/)", "", v))
        if no_value or PLACEHOLDER_TEXT.search(v):
            return f"{key}: {NOT_AVAILABLE}"
    return text


def pick_relevant_lines(lines, focus):
    """Short answer: the lines that match the question (with their parent bullet),
    otherwise the first lines of the section."""
    def indent(l):
        return len(l) - len(l.lstrip())

    chosen = set()
    if focus:
        stack = []  # (indent, line index) of the bullets above the current line
        for i, l in enumerate(lines):
            if not l.strip():
                continue
            while stack and stack[-1][0] >= indent(l):
                stack.pop()
            lw = words(l)
            if focus & (lw | {SYNONYMS[w] for w in lw if w in SYNONYMS}):
                chosen.add(i)
                chosen.update(j for _, j in stack)  # keep the headings it belongs to
            stack.append((indent(l), i))
    if not chosen:  # nothing specific matched -> start of the section
        chosen = range(len(lines))
    return [lines[i] for i in sorted(chosen)[:SHORT_LINES]]


SHORT_LINES = 6  # offline answers show this many lines first; "more" shows the whole section
MORE_ASK = re.compile(
    r"^\s*(more|more details?|details?|full|full details?|aur|aur batao|aur btao|detail me batao|"
    r"detail mein batao|explain more|tell me more|और|और बताओ|विस्तार से)\s*[.!?]*\s*$", re.I)


# ---------- Routes ----------

@app.get("/")
def index():
    return render_template("index.html")


DATA_URL = re.compile(r"^data:(image/(?:jpeg|png|webp|gif));base64,([A-Za-z0-9+/=]+)$")
MAX_IMAGES = 40  # per request, counted from the newest message backwards


def image_block(data_url: str):
    if not isinstance(data_url, str):
        return None
    m = DATA_URL.match(data_url)
    if not m:
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": m.group(1), "data": m.group(2)}}


def build_messages(history):
    """Turn the browser's chat history into Claude messages (text + images)."""
    if not isinstance(history, list):
        return []
    turns = [m for m in history
             if isinstance(m, dict) and m.get("role") in ("user", "assistant")][-20:]
    out, images_left = [], MAX_IMAGES
    for m in reversed(turns):  # newest first, so the latest uploads always fit
        text = str(m.get("content") or "")[:4000]
        blocks = []
        if m["role"] == "user":
            atts = m.get("attachments")
            for att in (atts if isinstance(atts, list) else [])[:10]:
                if not isinstance(att, dict):
                    continue
                if att.get("kind") == "video":
                    raw = att.get("frames")
                    frames = [b for b in map(image_block, (raw if isinstance(raw, list) else [])[:8]) if b]
                    if frames and images_left >= len(frames):
                        blocks.append({"type": "text", "text":
                            f"[Video '{str(att.get('name', 'video'))[:80]}', "
                            f"{att.get('duration', '?')} seconds long — {len(frames)} frames in order:]"})
                        blocks += frames
                        images_left -= len(frames)
                else:
                    b = image_block(att.get("data"))
                    if b and images_left > 0:
                        blocks.append(b)
                        images_left -= 1
        if blocks:
            blocks.append({"type": "text", "text": text or "Please look at this and help me with it."})
            out.append({"role": "user", "content": blocks})
        elif text:
            out.append({"role": m["role"], "content": text})
    return list(reversed(out))


def has_attachments(msg) -> bool:
    return bool(msg.get("attachments"))


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    history = data.get("messages", []) if isinstance(data, dict) else []
    messages = build_messages(history)
    if not messages or messages[-1]["role"] != "user":
        return jsonify({"error": "No question received."}), 400
    # Same filter as build_messages, so `last` is really the student's latest message.
    history = [m for m in history
               if isinstance(m, dict) and m.get("role") in ("user", "assistant")]

    if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        last = history[-1]
        if has_attachments(last):
            return Response(
                "📷 I can't read images or videos in offline mode. Ask the admin to turn on "
                "AI mode (set ANTHROPIC_API_KEY), or type your question instead.",
                mimetype="text/plain")
        question = str(last.get("content", ""))
        if PAPER_ASK.search(question) and not PATTERN_ASK.search(question):
            return Response(
                "📝 Here are the previous year question papers. Choose your semester, year and "
                "subject below and tap to open the PDF.\n\nAll papers are also in the BCA Learning "
                f"Resources Google Drive folder: {PAPERS_FOLDER_URL}",
                mimetype="text/plain")
        if NOTES_ASK.search(question) and not PAPER_ASK.search(question):
            return Response(
                "🗒 Here are the BCA notes. Choose your semester below and tap a subject to open or "
                "download the PDF. Each PDF has important questions with answers and unit-wise revision notes.",
                mimetype="text/plain")
        if MORE_ASK.match(question):
            # "more" -> full section for the student's previous question
            prev = [str(m.get("content", "")) for m in history[:-1] if m.get("role") == "user"]
            prev = [q for q in prev if not MORE_ASK.match(q)]
            if prev:
                return Response(offline_answer(prev[-1], full=True), mimetype="text/plain")
        return Response(offline_answer(question), mimetype="text/plain")

    if rate_limited(request.remote_addr or "unknown"):
        return Response("⏳ You're asking very fast. Please wait a minute and try again.",
                        status=429, mimetype="text/plain")

    client = anthropic.Anthropic()
    system = [{
        "type": "text",
        "text": build_system_prompt(load_kb()),
        "cache_control": {"type": "ephemeral"},
    }]

    def generate():
        try:
            with client.beta.messages.stream(
                model=MODEL,
                max_tokens=4000,
                system=system,
                messages=messages,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                for text in stream.text_stream:
                    yield text
                final = stream.get_final_message()
                if final.stop_reason == "refusal":
                    yield "\n\nSorry, I can't help with that. Please ask about the BCA course."
        except anthropic.AuthenticationError:
            yield "Server error: the API key is invalid. Ask the admin to check ANTHROPIC_API_KEY."
        except anthropic.RateLimitError:
            yield "Too many questions right now. Please wait a minute and try again."
        except anthropic.APIStatusError as e:
            app.logger.error("API error: %s", e)
            yield "Sorry, something went wrong. Please try again."
        except anthropic.APIConnectionError:
            yield "Can't reach the AI service. Check the internet connection."
        except Exception:  # never leave the student with a half-broken reply
            app.logger.exception("Unexpected error while answering")
            yield "\n\nSorry, something went wrong. Please try again."

    return Response(generate(), mimetype="text/plain")


PAPER_ASK = re.compile(r"papers?\b|pyq|previous year|old paper|question bank|प्रश्न ?पत्र|पेपर", re.I)
PATTERN_ASK = re.compile(r"pattern|format|blueprint|marking|scheme|पैटर्न", re.I)
PAPERS_PATH = BASE_DIR / "papers.json"
PAPERS_FOLDER_URL = "https://drive.google.com/drive/folders/1MOHODr70v5DvKumFAKpRoHXPp7VLiJGS"


@app.get("/api/papers")
def papers():
    """Previous-year question paper index (built from the Google Drive folder)."""
    try:
        data = json.loads(PAPERS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"papers": []}
    data.setdefault("folder", PAPERS_FOLDER_URL)
    return jsonify(data)


NOTES_ASK = re.compile(r"\bnotes?\b|study material|नोट्स|नोट", re.I)
NOTES_PATH = BASE_DIR / "notes.json"


@app.get("/api/notes")
def notes():
    """Semester-wise subject notes (PDFs built by build_notes.py)."""
    try:
        data = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"notes": []}
    return jsonify(data)


@app.get("/api/mode")
def mode():
    online = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    return jsonify({"mode": "ai" if online else "offline"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
