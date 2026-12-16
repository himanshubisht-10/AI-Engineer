// Builds the pages.dev site from source.html (a copy of the live claude.ai chatbot page).
// Run: node pages/build.js   ->  writes pages/public/ (index.html + question paper PDFs)
const fs = require('fs'), path = require('path');
const dir = __dirname, out = path.join(dir, 'public');

let html = fs.readFileSync(path.join(dir, 'source.html'), 'utf8').replace(/\r\n/g, '\n');

// The claude.ai copy is wrapped in an extra <html><body> shell: keep only the real page inside it.
const start = html.indexOf('<!DOCTYPE html>');
const end = html.lastIndexOf('</html>', html.lastIndexOf('</html>') - 1);
if (start > 0 && end > start) html = html.slice(start, end + '</html>'.length) + '\n';

// Add the stand-in for the claude.ai features just before the main script.
const main = html.lastIndexOf('<script>', html.indexOf('const $ = id =>'));
if (main < 0) throw new Error('Main script not found');
html = html.slice(0, main) + `<script>\n${fs.readFileSync(path.join(dir, 'shim.js'), 'utf8')}</script>\n` + html.slice(main);

const edits = [
  // Question paper PDFs are hosted on this site, so /static/ links can open directly.
  ["const safeUrl = u => /^https:\\/\\//.test(u || '') ? u : '';", "const safeUrl = u => /^(https:\\/\\/|\\/static\\/)/.test(u || '') ? u : '';"],
  ["'The AI isn\\'t available here. Open this page on claude.ai while signed in, and allow it to ask Claude when prompted.'",
   "'The AI isn\\'t reachable right now. Check your internet and try again.'"],
  ["'Too many questions right now. Please wait a minute and try again.'",
   "'Too many questions right now. Please wait a minute (or try again later today) and ask again.'"],
  ["'Voice typing works in Chrome or Edge, or in the Claude desktop app. You can keep typing here.'",
   "'Voice typing works in Chrome or Edge. You can keep typing here.'"],
];
for (const [from, to] of edits) {
  const n = html.split(from).length - 1;
  if (n !== 1) throw new Error(`Expected exactly one match (found ${n}) for: ${from.slice(0, 60)}`);
  html = html.replace(from, () => to);
}

fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(path.join(out, 'index.html'), html);
fs.cpSync(path.join(dir, '..', 'static', 'papers'), path.join(out, 'static', 'papers'), { recursive: true });
console.log(`Built ${path.join(out, 'index.html')} (${Math.round(html.length / 1024)} KB) and copied question papers.`);
