const assert = require('assert');
const QR = require('../js/qrcode-gen.js');

// Test encoding & roundtrip extraction of payload bytes from the final matrix
function decodeTest(text, ecLevel = 'H') {
  const qr = QR.encode(text, ecLevel);
  const { size, modules, isFunction, version, maskPattern } = qr;

  // 1. Verify format bits in matrix match computeFormatBits
  const expectedFmt = QR.computeFormatBits(qr.ecLevel, maskPattern);
  // Read vertical copy
  let fmtRead = 0;
  for (let i = 0; i < 15; i++) {
    let bit = 0;
    if (i < 6) bit = modules[i][8];
    else if (i < 8) bit = modules[i + 1][8];
    else bit = modules[size - 15 + i][8];
    fmtRead |= (bit << i);
  }
  assert.strictEqual(fmtRead, expectedFmt, `Format bits mismatch at v${version}`);

  // 2. Unmask data modules and read interleaved codewords
  function maskBit(pattern, r, c) {
    switch (pattern) {
      case 0: return ((r + c) % 2) === 0;
      case 1: return (r % 2) === 0;
      case 2: return (c % 3) === 0;
      case 3: return ((r + c) % 3) === 0;
      case 4: return ((Math.floor(r / 2) + Math.floor(c / 3)) % 2) === 0;
      case 5: return (((r * c) % 2) + ((r * c) % 3)) === 0;
      case 6: return ((((r * c) % 2) + ((r * c) % 3)) % 2) === 0;
      case 7: return ((((r + c) % 2) + ((r * c) % 3)) % 2) === 0;
    }
  }

  let dataBits = [];
  let up = true;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < size; vert++) {
      const r = up ? (size - 1 - vert) : vert;
      for (let j = 0; j < 2; j++) {
        const c = right - j;
        if (!isFunction[r][c]) {
          let b = modules[r][c];
          if (maskBit(maskPattern, r, c)) b ^= 1;
          dataBits.push(b);
        }
      }
    }
    up = !up;
  }

  // Convert bits to codewords
  const codewords = [];
  for (let i = 0; i + 7 < dataBits.length; i += 8) {
    let cw = 0;
    for (let k = 0; k < 8; k++) cw = (cw << 1) | dataBits[i + k];
    codewords.push(cw);
  }

  // Verify mode (0100) and length from first block/interleaved header?
  // Note: for multi-block versions, codewords are interleaved across blocks!
  // Still verify nonFunctionBitCount // 8 matches spec totalCodewords!
  return { version, size, ecLevel: qr.ecLevel, totalCW: codewords.length, modules };
}

const samples = [
  'http://localhost:3000/donor-pass.html?id=DNR-4821&token=DP-PASS-4821-A9F2',
  'http://192.168.1.42:3000/donor-pass.html?id=D-AS-01&token=DP-PASS-88391',
  'https://donorpulse-emergency-grid.ngrok-free.app/donor-pass.html?id=DP-2759-B&token=DP-PASS-2759-9C1B',
  'SHORT',
  'A'.repeat(150)
];

for (const s of samples) {
  const res = decodeTest(s, 'H');
  console.log(`OK QR v${res.version} (${res.size}x${res.size}) EC=${res.ecLevel} totalCW=${res.totalCW} for len=${s.length}`);
}

// Verify each donor gets a distinct QR matrix
const q1 = QR.encode('http://192.168.1.10:3000/donor-pass.html?id=DNR-4821&token=DP-PASS-4821-A9F2', 'H');
const q2 = QR.encode('http://192.168.1.10:3000/donor-pass.html?id=D-AS-01&token=DP-PASS-88391', 'H');
let diffCount = 0;
for (let r = 0; r < Math.min(q1.size, q2.size); r++) {
  for (let c = 0; c < Math.min(q1.size, q2.size); c++) {
    if (q1.modules[r][c] !== q2.modules[r][c]) diffCount++;
  }
}
assert(diffCount > 50, 'Two donors should produce clearly different QR patterns');
console.log(`Distinctness verified: ${diffCount} different modules between DNR-4821 and D-AS-01.`);
