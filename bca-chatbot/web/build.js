// Builds web/index.html (the online version of the chatbot) from page.html,
// putting bca_info.md, papers.json and notes.json into the page.
// Run:  node web/build.js
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const read = f => fs.readFileSync(path.join(root, f), 'utf8');
// JSON inside <script>: write each < as < so the text can't close the tag.
const js = v => JSON.stringify(v).replace(/</g, '\\u003c').replace(new RegExp('\\u2028', 'g'), '\\u2028').replace(new RegExp('\\u2029', 'g'), '\\u2029');

let page = fs.readFileSync(path.join(__dirname, 'page.html'), 'utf8');
page = page
  .replace('/*KB*/""', () => js(read('bca_info.md')))
  .replace('/*PAPERS*/{}', () => js(JSON.parse(read('papers.json'))))
  .replace('/*NOTES*/{}', () => js(JSON.parse(read('notes.json'))))
  .replace('/*ROLE*/""', () => js(read('web/role_prompt.md')));

fs.writeFileSync(path.join(__dirname, 'index.html'), page);
console.log('Wrote web/index.html,', Math.round(page.length / 1024), 'KB');
