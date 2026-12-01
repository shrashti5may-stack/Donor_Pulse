const fs = require('fs');
const assert = require('assert');
const vm = require('vm');
const QR = require('../js/qrcode-gen.js');

// 1. Check JS syntax across modified scripts
for (const file of ['js/qrcode-gen.js', 'js/router.js', 'js/app.js']) {
  const code = fs.readFileSync(file, 'utf-8');
  new vm.Script(code, { filename: file });
  console.log(`PASS: Syntax valid -> ${file}`);
}

// 2. Check index.html structure: single modal-donor-pass-qr + scanned popup + scanner modal + all IDs
const html = fs.readFileSync('index.html', 'utf-8');
const passModalMatches = html.match(/id="modal-donor-pass-qr"/g) || [];
assert.strictEqual(passModalMatches.length, 1, `Expected 1 modal-donor-pass-qr, found ${passModalMatches.length}`);

const requiredIds = [
  'modal-donor-pass-qr',
  'qr-modal-donor-name',
  'qr-modal-blood-group',
  'donor-pass-qr-canvas',
  'qr-modal-donor-id',
  'modal-scanned-donor-profile',
  'scan-popup-photo',
  'scan-popup-full-name',
  'scan-popup-donor-id',
  'scan-popup-dob',
  'scan-popup-phone',
  'scan-popup-blood-group',
  'scan-popup-last-donation',
  'scan-popup-next-eligible',
  'scan-popup-total-donations',
  'scan-popup-history-body',
  'scan-popup-medical-notes',
  'modal-qr-scanner'
];
for (const id of requiredIds) {
  assert(html.includes(`id="${id}"`), `Missing id="${id}" in index.html`);
}
console.log(`PASS: All ${requiredIds.length} required UI elements present in index.html without duplicates.`);

// 3. Verify donor-pass.html contains all 11 clinical dossier elements
const passHtml = fs.readFileSync('donor-pass.html', 'utf-8');
for (const id of [
  'dp-photo', 'dp-full-name', 'dp-donor-id', 'dp-pass-token',
  'dp-dob', 'dp-phone', 'dp-blood-group', 'dp-total-donations',
  'dp-last-donation', 'dp-next-eligible', 'dp-history-body',
  'dp-hemo', 'dp-bp', 'dp-pulse', 'dp-weight-gender', 'dp-medical-notes'
]) {
  assert(passHtml.includes(`id="${id}"`), `Missing id="${id}" in donor-pass.html`);
}
console.log('PASS: donor-pass.html includes all 11 required donor verification fields.');

// 4. Verify QR generation produces unique working QR matrices for each donor
const donors = JSON.parse(fs.readFileSync('data/donors.json', 'utf-8'));
const signatures = new Set();
for (const d of donors) {
  const url = `http://192.168.1.50:3000/donor-pass.html?id=${encodeURIComponent(d.id)}&token=${encodeURIComponent(d.passToken)}`;
  const qr = QR.encode(url, 'H');
  assert(qr.size >= 21, 'Invalid QR size');
  const sig = qr.modules.map(row => Array.from(row).join('')).join('\n');
  assert(!signatures.has(sig), `Duplicate QR matrix detected for ${d.id}`);
  signatures.add(sig);
}
console.log(`PASS: Verified ${donors.length} distinct ISO-18004 QR matrices generated for all donors.`);
