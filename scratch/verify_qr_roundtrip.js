const assert = require('assert');
const QR = require('../js/qrcode-gen.js');

// Verify Version 1-H exact byte recovery for 'SHORT'
const qr = QR.encode('SHORT', 'H');
assert.strictEqual(qr.version, 1);

function maskBit(pattern, r, c) {
  switch (pattern) {
    case 0: return ((r + c) % 2) === 0;
    case 1: return (r % 2) === 0;
    case 2: return (c % 3) === 0;
    case 3: return ((r + c) % 3) === 0;
    case 4: return ((Math.floor(r / 2) + Math.floor(c / 3)) % 2) === 0;
    case 5: return (((r * c) % 2) + ((r * c) % 3)) === 0;
    case 6: return ((((r * c) % 2) + ((r * c) % 3)) % 2) === 0;
    case 7: return ((((r + c) % 2) + ((r + c) % 3)) % 2) === 0;
  }
}

const dataBits = [];
let up = true;
for (let right = qr.size - 1; right >= 1; right -= 2) {
  if (right === 6) right = 5;
  for (let vert = 0; vert < qr.size; vert++) {
    const r = up ? (qr.size - 1 - vert) : vert;
    for (let j = 0; j < 2; j++) {
      const c = right - j;
      if (!qr.isFunction[r][c]) {
        let b = qr.modules[r][c];
        if (maskBit(qr.maskPattern, r, c)) b ^= 1;
        dataBits.push(b);
      }
    }
  }
  up = !up;
}

const cw = [];
for (let i = 0; i + 7 < dataBits.length; i += 8) {
  let v = 0;
  for (let k = 0; k < 8; k++) v = (v << 1) | dataBits[i + k];
  cw.push(v);
}

// Check RS remainder matches cw[9..25]
const ecCheck = Array.from(QR.rsComputeRemainder(cw.slice(0, 9), 17));
assert.deepStrictEqual(cw.slice(9, 26), ecCheck, 'RS EC bytes mismatch!');

// Decode bits back to text
const mode = (cw[0] >>> 4) & 0xF;
const len = ((cw[0] & 0xF) << 4) | ((cw[1] >>> 4) & 0xF);
assert.strictEqual(mode, 0b0100);
assert.strictEqual(len, 5);
let decoded = '';
for (let i = 0; i < len; i++) {
  const ch = ((cw[1 + i] & 0xF) << 4) | ((cw[2 + i] >>> 4) & 0xF);
  decoded += String.fromCharCode(ch);
}
assert.strictEqual(decoded, 'SHORT');
console.log('Full ISO-18004 roundtrip & RS syndrome verified: decoded =', decoded);
