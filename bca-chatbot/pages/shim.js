// Stand-in for the claude.ai page features, so the chatbot works on any website without a sign-in:
// - sample: answers come from /api/chat (Gemini; the key stays on the server)
// - downloads: PDF / Word files are saved by the browser
// - dictation: voice typing uses the browser's speech recognition (Chrome / Edge)
(() => {
  const toB64 = blob => new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1]);
    r.onerror = rej;
    r.readAsDataURL(blob);
  });

  // ---------- Offline answers ----------
  // When the AI can't be reached (no key yet, free limit used up, no internet, page opened as a file),
  // reply with the best-matching part of the college information instead of failing.
  const SYN = {
    fee: 'fees', fess: 'fees', shulk: 'fees', 'फीस': 'fees', 'शुल्क': 'fees', paisa: 'fees', kharcha: 'fees',
    silabus: 'syllabus', 'सिलेबस': 'syllabus', 'पाठ्यक्रम': 'syllabus', subject: 'syllabus', subjects: 'syllabus',
    pravesh: 'admission', 'प्रवेश': 'admission', 'एडमिशन': 'admission', yogyata: 'eligibility', 'योग्यता': 'eligibility',
    pariksha: 'exam', 'परीक्षा': 'exam', exams: 'exam', result: 'results', paper: 'papers', pyq: 'papers',
    timetable: 'time table', routine: 'time table', class: 'time table', classes: 'time table', period: 'time table',
    naukri: 'job', 'नौकरी': 'job', jobs: 'job', placement: 'placements', package: 'salary', 'सैलरी': 'salary',
    hajri: 'attendance', 'हाजिरी': 'attendance', chatravritti: 'scholarships', scholarship: 'scholarships',
    teacher: 'faculty', teachers: 'faculty', sir: 'faculty', madam: 'faculty', practicals: 'practical', lab: 'practical',
    internal: 'internal', youtube: 'youtube', channel: 'youtube', ai: 'ai', ml: 'machine learning', roadmap: 'roadmap',
  };
  const STOP = new Set('the and for what how kya hai hain kaise kitni kitna kab kaun mujhe mera meri batao bataiye please about tell give with this that from are you can bca college me mein ka ki ke ko se aur or is of to in on a an'.split(' '));
  let sections = null;
  function kbSections() {
    if (sections) return sections;
    const kb = typeof KB === 'string' ? KB : '';
    sections = kb.split(/\n## /).slice(1).map(s => {
      const i = s.indexOf('\n');
      return { title: s.slice(0, i).trim(), body: s.slice(i + 1).trim() };
    });
    return sections;
  }
  function offlineAnswer(messages) {
    const lastUser = [...messages].reverse().find(m => m.role === 'user');
    const q = String((lastUser && lastUser.content) || '').toLowerCase();
    const words = (q.match(/[a-z0-9]+|[ऀ-ॿ]+/g) || []).filter(w => w.length > 1 && !STOP.has(w));
    const terms = [...new Set(words.flatMap(w => SYN[w] ? [w, SYN[w]] : [w]))];
    const semM = q.match(/(?:sem(?:ester)?|सेमेस्टर)\s*-?\s*(\d)|(\d)\s*(?:st|nd|rd|th)?\s*(?:sem|सेमेस्टर)/);
    const sem = semM ? (semM[1] || semM[2]) : null;
    let best = null, bestScore = 0;
    for (const s of kbSections()) {
      const t = s.title.toLowerCase(), b = s.body.toLowerCase();
      let score = sem && t.includes('semester ' + sem) ? 8 : 0;
      for (const w of terms) {
        if (t.includes(w)) score += 6;
        score += Math.min(b.split(w).length - 1, 5);
      }
      if (score > bestScore) { bestScore = score; best = s; }
    }
    // "What is BCA?" style questions use only common words: answer with the BCA overview.
    if (bestScore < 3 && /\bbca\b|बीसीए/.test(q)) {
      best = kbSections().find(s => s.title.startsWith('New to BCA')) || kbSections().find(s => s.title.startsWith('BCA Course Details')) || best;
      if (best) bestScore = 3;
    }
    const note = '\n\n_(Quick answer from the college information. The AI is not connected right now, so I can\'t explain topics or write notes yet.)_';
    if (!best || bestScore < 3) {
      return 'Sorry, the AI is not connected right now, so I can only answer from the college information.\n\nYou can ask about: **fees**, **admission**, **eligibility**, **syllabus**, **exams and results**, **question papers**, **time table**, **attendance**, **practical exam**, **careers and jobs**, **roadmaps** and **YouTube channels**.';
    }
    const lines = best.body.split('\n');
    const shown = lines.slice(0, 14).join('\n');
    return `**${best.title}**\n\n${shown}${lines.length > 14 ? '\n…' : ''}${note.replace(/_/g, '')}`;
  }

  async function sample(messages, opts = {}) {
    try {
      return await askAI(messages, opts);
    } catch (e) {
      if (e && (e.name === 'AbortError' || e.text)) throw e;   // stopped by the student, or a partial AI answer
      const text = offlineAnswer(messages);
      if (opts.onText) opts.onText({ text });
      return { text, truncated: false };
    }
  }

  async function askAI(messages, opts) {
    const images = await Promise.all((opts.images || []).map(async b => ({ mime: b.type || 'image/jpeg', data: await toB64(b) })));
    let res;
    try {
      res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ messages, images }),
        signal: opts.signal,
      });
    } catch (e) {
      if (e && e.name === 'AbortError') throw e;
      throw { code: 'network' };
    }
    if (res.status === 429) throw { code: 'rate_limited' };
    if (!res.ok || !res.body) throw { code: 'server' };

    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = '', text = '', finish = '';
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (!line.startsWith('data:')) continue;
        let j;
        try { j = JSON.parse(line.slice(5)); } catch (e) { continue; }
        if (j.error) throw { code: j.error.code === 429 ? 'rate_limited' : 'server', text: text || undefined };
        const c = j.candidates && j.candidates[0];
        if (!c) continue;
        for (const p of (c.content && c.content.parts) || []) if (p.text && !p.thought) text += p.text;
        if (c.finishReason) finish = c.finishReason;
        if (opts.onText) opts.onText({ text });
      }
    }
    return { text, truncated: finish === 'MAX_TOKENS' };
  }
  sample.limits = async () => ({ images: true });

  const downloads = {
    async save({ filename, data }) {
      const u = URL.createObjectURL(data);
      const a = document.createElement('a');
      a.href = u; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(u), 10000);
    },
  };

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let dictation = null;
  if (SR) {
    const h = { partial() {}, final() {}, state() {} };
    let rec = null;
    dictation = {
      onPartial(f) { h.partial = f; },
      onFinal(f) { h.final = f; },
      onState(f) { h.state = f; },
      start() {
        return new Promise((res, rej) => {
          rec = new SR();
          rec.lang = 'en-IN'; rec.interimResults = true; rec.continuous = true;
          rec.onstart = () => { h.state({ state: 'listening' }); res(); };
          rec.onresult = e => {
            let interim = '';
            for (let i = e.resultIndex; i < e.results.length; i++) {
              const r = e.results[i];
              if (r.isFinal) h.final({ text: r[0].transcript.trim() });
              else interim += r[0].transcript;
            }
            h.partial({ text: interim });
          };
          rec.onerror = e => { if (e.error === 'not-allowed' || e.error === 'service-not-allowed') rej({ code: 'not_granted' }); };
          rec.onend = () => h.state({ state: 'idle' });
          try { rec.start(); } catch (e) { rej(e); }
        });
      },
      async stop() { if (rec) rec.stop(); },
    };
  }

  const features = { sample, downloads, dictation };
  window.claude = { use: name => Promise.resolve(features[name] || null) };
})();
