// POST /api/chat: sends the student's chat to Google Gemini and streams the answer back.
// The API key is stored only as the Cloudflare secret GEMINI_API_KEY; the page never sees it.
// Optional setting GEMINI_MODEL picks the model (default: gemini-flash-latest).

const MAX_BODY = 12 * 1024 * 1024;
const IMAGE_TYPES = ['image/jpeg', 'image/png', 'image/webp'];

const fail = (status, error) =>
  new Response(JSON.stringify({ error }), { status, headers: { 'content-type': 'application/json' } });

export async function onRequestPost({ request, env }) {
  if (!env.GEMINI_API_KEY) return fail(500, 'GEMINI_API_KEY is not set');

  // Only this site's own page may use the endpoint from a browser.
  const origin = request.headers.get('origin');
  if (origin && new URL(origin).host !== new URL(request.url).host) return fail(403, 'Forbidden');
  if ((+request.headers.get('content-length') || 0) > MAX_BODY) return fail(413, 'Too large');

  let body;
  try { body = await request.json(); } catch { return fail(400, 'Bad JSON'); }
  const msgs = Array.isArray(body.messages) ? body.messages.slice(-24) : [];
  if (!msgs.length) return fail(400, 'No messages');

  // The page sends its instructions as a first user turn answered by "OK"; Gemini gets them as the system instruction.
  let system = '';
  if (msgs.length > 2 && msgs[0].role === 'user' && msgs[1].role === 'assistant' && msgs[1].content === 'OK') {
    system = String(msgs[0].content).replace(/\n\nReply "OK" to confirm you are ready\.$/, '');
    msgs.splice(0, 2);
  }

  const contents = [];
  for (const m of msgs) {
    const role = m.role === 'assistant' ? 'model' : 'user';
    const text = String(m.content || '').slice(0, 60000) || '…';
    const prev = contents[contents.length - 1];
    if (prev && prev.role === role) prev.parts[0].text += '\n\n' + text;
    else contents.push({ role, parts: [{ text }] });
  }
  while (contents.length && contents[0].role !== 'user') contents.shift();
  if (!contents.length) return fail(400, 'No question');

  const last = contents[contents.length - 1];
  const images = Array.isArray(body.images) ? body.images.slice(0, 20) : [];
  if (last.role === 'user') {
    for (const img of images) {
      if (img && IMAGE_TYPES.includes(img.mime) && typeof img.data === 'string') {
        last.parts.push({ inline_data: { mime_type: img.mime, data: img.data } });
      }
    }
  }

  const model = env.GEMINI_MODEL || 'gemini-flash-latest';
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:streamGenerateContent?alt=sse`;
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-goog-api-key': env.GEMINI_API_KEY },
    body: JSON.stringify({
      ...(system && { systemInstruction: { parts: [{ text: system }] } }),
      contents,
      generationConfig: { maxOutputTokens: 16384, temperature: 0.6 },
    }),
  });

  if (!res.ok) {
    console.log('Gemini error', res.status, (await res.text()).slice(0, 800));
    return fail(res.status === 429 ? 429 : 502, res.status === 429 ? 'Rate limited' : 'AI error');
  }
  return new Response(res.body, {
    headers: { 'content-type': 'text/event-stream; charset=utf-8', 'cache-control': 'no-store' },
  });
}
