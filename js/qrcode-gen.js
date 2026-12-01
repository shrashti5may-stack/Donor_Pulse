/**
 * DonorPulse ISO/IEC 18004 QR Code Generator (Zero-Dependency Pure JS)
 * Generates genuine, scannable QR codes (Versions 1-16, UTF-8 Byte Mode, EC Level H / M)
 * with optional centered DonorPulse blood-drop emblem sized safely inside 30% EC tolerance.
 */
(function(global) {
  'use strict';

  // GF(256) arithmetic with primitive polynomial 0x11D (x^8 + x^4 + x^3 + x^2 + 1)
  const GF_EXP = new Uint8Array(512);
  const GF_LOG = new Uint8Array(256);
  (function initGF() {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      GF_EXP[i] = x;
      GF_LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11D;
    }
    for (let i = 255; i < 512; i++) {
      GF_EXP[i] = GF_EXP[i - 255];
    }
  })();

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return GF_EXP[GF_LOG[a] + GF_LOG[b]];
  }

  function rsGeneratorPoly(degree) {
    let poly = [1];
    for (let i = 0; i < degree; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = GF_EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsComputeRemainder(data, ecCount) {
    const gen = rsGeneratorPoly(ecCount);
    const res = new Uint8Array(data.length + ecCount);
    res.set(data, 0);
    for (let i = 0; i < data.length; i++) {
      const coef = res[i];
      if (coef !== 0) {
        for (let j = 1; j < gen.length; j++) {
          res[i + j] ^= gfMul(gen[j], coef);
        }
      }
    }
    return res.slice(data.length);
  }

  // Alignment pattern coordinates for Versions 1..16 (ISO/IEC 18004 Annex E)
  const ALIGNMENT_COORDS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
    11: [6, 30, 54],
    12: [6, 32, 58],
    13: [6, 34, 62],
    14: [6, 26, 46, 66],
    15: [6, 26, 48, 70],
    16: [6, 26, 50, 74]
  };

  // [totalCodewords, ecCodewordsPerBlock, g1Blocks, g1DataCW, g2Blocks, g2DataCW]
  const EC_TABLE = {
    // Error Correction Level H (30% recovery - format bits: 10, index 2)
    H: {
      1:  [26,  17, 1,  9,  0,  0],
      2:  [44,  28, 1, 16,  0,  0],
      3:  [70,  22, 2, 13,  0,  0],
      4:  [100, 16, 4,  9,  0,  0],
      5:  [134, 22, 2, 11,  2, 12],
      6:  [172, 28, 4, 15,  0,  0],
      7:  [196, 26, 4, 13,  1, 14],
      8:  [242, 26, 4, 14,  2, 15],
      9:  [292, 24, 4, 12,  4, 13],
      10: [346, 28, 6, 15,  2, 16],
      11: [404, 24, 3, 12,  8, 13],
      12: [466, 28, 7, 14,  4, 15],
      13: [532, 22, 12, 11, 4, 12],
      14: [581, 24, 11, 12, 5, 13],
      15: [655, 24, 11, 12, 7, 13],
      16: [733, 30, 3, 15, 13, 16]
    },
    // Error Correction Level M (15% recovery - format bits: 00, index 0)
    M: {
      1:  [26,  10, 1, 16,  0,  0],
      2:  [44,  16, 1, 28,  0,  0],
      3:  [70,  26, 1, 44,  0,  0],
      4:  [100, 18, 2, 32,  0,  0],
      5:  [134, 24, 2, 43,  0,  0],
      6:  [172, 16, 4, 27,  0,  0],
      7:  [196, 18, 4, 31,  0,  0],
      8:  [242, 22, 2, 38,  2, 39],
      9:  [292, 22, 3, 36,  2, 37],
      10: [346, 26, 4, 43,  1, 44],
      11: [404, 30, 1, 50,  4, 51],
      12: [466, 22, 6, 36,  2, 37],
      13: [532, 22, 8, 37,  1, 38],
      14: [581, 24, 4, 40,  5, 41],
      15: [655, 24, 5, 41,  5, 42],
      16: [733, 28, 7, 45,  3, 46]
    }
  };

  function utf8ToBytes(str) {
    if (typeof TextEncoder !== 'undefined') {
      return Array.from(new TextEncoder().encode(str));
    }
    const bytes = [];
    const s = unescape(encodeURIComponent(str));
    for (let i = 0; i < s.length; i++) {
      bytes.push(s.charCodeAt(i));
    }
    return bytes;
  }

  function getTotalDataCodewords(spec) {
    return spec[2] * spec[3] + spec[4] * spec[5];
  }

  function chooseVersion(byteLen, ecLevel) {
    const table = EC_TABLE[ecLevel] || EC_TABLE.H;
    for (let v = 1; v <= 16; v++) {
      const dataCapBits = getTotalDataCodewords(table[v]) * 8;
      const ccBits = v >= 10 ? 16 : 8;
      const neededBits = 4 + ccBits + byteLen * 8;
      if (neededBits <= dataCapBits) {
        return v;
      }
    }
    return null;
  }

  function computeFormatBits(ecLevel, maskPattern) {
    // EC format indicators: L=01, M=00, Q=11, H=10
    const ecIndicator = ecLevel === 'M' ? 0 : 2;
    const data = (ecIndicator << 3) | (maskPattern & 7);
    let rem = data << 10;
    const gen = 0x537; // x^10 + x^8 + x^5 + x^4 + x^2 + x + 1
    for (let bit = 14; bit >= 10; bit--) {
      if ((rem >>> bit) & 1) {
        rem ^= gen << (bit - 10);
      }
    }
    return ((data << 10) | rem) ^ 0x5412;
  }

  function computeVersionBits(version) {
    let rem = version << 12;
    const gen = 0x1F25; // x^12 + x^11 + x^10 + x^9 + x^8 + x^5 + x^2 + 1
    for (let bit = 17; bit >= 12; bit--) {
      if ((rem >>> bit) & 1) {
        rem ^= gen << (bit - 12);
      }
    }
    return (version << 12) | rem;
  }

  function buildDataStream(bytes, version, spec) {
    const totalDataCW = getTotalDataCodewords(spec);
    const totalDataBits = totalDataCW * 8;
    const bits = [];

    function pushBits(val, len) {
      for (let i = len - 1; i >= 0; i--) {
        bits.push((val >>> i) & 1);
      }
    }

    // Mode 0100 (Byte)
    pushBits(0b0100, 4);
    // Character count
    const ccLen = version >= 10 ? 16 : 8;
    pushBits(bytes.length, ccLen);
    // Payload bytes
    for (let i = 0; i < bytes.length; i++) {
      pushBits(bytes[i], 8);
    }
    // Terminator up to 4 zeros
    const termLen = Math.min(4, totalDataBits - bits.length);
    for (let i = 0; i < termLen; i++) bits.push(0);
    // Byte alignment
    while (bits.length % 8 !== 0) bits.push(0);

    // Convert to bytes
    const dataCW = [];
    for (let i = 0; i < bits.length; i += 8) {
      let b = 0;
      for (let j = 0; j < 8; j++) b = (b << 1) | bits[i + j];
      dataCW.push(b);
    }

    // Pad codewords 0xEC, 0x11
    const pads = [0xEC, 0x11];
    let pIdx = 0;
    while (dataCW.length < totalDataCW) {
      dataCW.push(pads[pIdx % 2]);
      pIdx++;
    }

    // Split into RS blocks & interleave
    const ecPerBlock = spec[1];
    const g1Count = spec[2], g1Len = spec[3];
    const g2Count = spec[4], g2Len = spec[5];

    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;

    for (let b = 0; b < g1Count; b++) {
      const blk = dataCW.slice(offset, offset + g1Len);
      offset += g1Len;
      dataBlocks.push(blk);
      ecBlocks.push(rsComputeRemainder(blk, ecPerBlock));
    }
    for (let b = 0; b < g2Count; b++) {
      const blk = dataCW.slice(offset, offset + g2Len);
      offset += g2Len;
      dataBlocks.push(blk);
      ecBlocks.push(rsComputeRemainder(blk, ecPerBlock));
    }

    const interleaved = [];
    const maxDataLen = Math.max(g1Len, g2Len);
    for (let i = 0; i < maxDataLen; i++) {
      for (let b = 0; b < dataBlocks.length; b++) {
        if (i < dataBlocks[b].length) {
          interleaved.push(dataBlocks[b][i]);
        }
      }
    }
    for (let i = 0; i < ecPerBlock; i++) {
      for (let b = 0; b < ecBlocks.length; b++) {
        interleaved.push(ecBlocks[b][i]);
      }
    }

    return interleaved;
  }

  function createEmptyMatrix(size) {
    const modules = [];
    const isFunction = [];
    for (let r = 0; r < size; r++) {
      modules.push(new Uint8Array(size));
      isFunction.push(new Uint8Array(size));
    }
    return { size, modules, isFunction };
  }

  function setFunctionModule(mat, r, c, dark) {
    mat.modules[r][c] = dark ? 1 : 0;
    mat.isFunction[r][c] = 1;
  }

  function drawFinder(mat, topR, leftC) {
    const size = mat.size;
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = topR + dr;
        const c = leftC + dc;
        if (r < 0 || r >= size || c < 0 || c >= size) continue;
        const inSeparator = dr === -1 || dr === 7 || dc === -1 || dc === 7;
        const isDark = !inSeparator && (
          dr === 0 || dr === 6 || dc === 0 || dc === 6 ||
          (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4)
        );
        setFunctionModule(mat, r, c, isDark);
      }
    }
  }

  function drawAlignment(mat, centerR, centerC) {
    for (let dr = -2; dr <= 2; dr++) {
      for (let dc = -2; dc <= 2; dc++) {
        const dist = Math.max(Math.abs(dr), Math.abs(dc));
        setFunctionModule(mat, centerR + dr, centerC + dc, dist === 2 || dist === 0);
      }
    }
  }

  function drawFunctionPatterns(mat, version) {
    const size = mat.size;
    // 3 Finder Patterns + Separators
    drawFinder(mat, 0, 0);
    drawFinder(mat, 0, size - 7);
    drawFinder(mat, size - 7, 0);

    // Timing Patterns
    for (let i = 8; i < size - 8; i++) {
      const dark = (i % 2 === 0);
      setFunctionModule(mat, 6, i, dark);
      setFunctionModule(mat, i, 6, dark);
    }

    // Alignment Patterns
    const coords = ALIGNMENT_COORDS[version] || [];
    for (let i = 0; i < coords.length; i++) {
      for (let j = 0; j < coords.length; j++) {
        const r = coords[i];
        const c = coords[j];
        // Skip overlaps with 3 finders
        if ((r === 6 && c === 6) ||
            (r === 6 && c === size - 7) ||
            (r === size - 7 && c === 6)) {
          continue;
        }
        drawAlignment(mat, r, c);
      }
    }

    // Reserve Format Information slots (dummy false, overwritten per mask)
    for (let i = 0; i <= 8; i++) {
      if (i !== 6) {
        setFunctionModule(mat, 8, i, false);
        setFunctionModule(mat, i, 8, false);
      }
    }
    for (let i = size - 8; i < size; i++) {
      setFunctionModule(mat, 8, i, false);
      setFunctionModule(mat, i, 8, false);
    }
    // Dark module always at (4*version + 9, 8) = (size - 8, 8)
    setFunctionModule(mat, size - 8, 8, true);

    // Version Information for versions >= 7
    if (version >= 7) {
      const verBits = computeVersionBits(version);
      for (let i = 0; i < 18; i++) {
        const bit = ((verBits >>> i) & 1) === 1;
        const a = Math.floor(i / 3);
        const b = size - 11 + (i % 3);
        setFunctionModule(mat, a, b, bit);
        setFunctionModule(mat, b, a, bit);
      }
    }
  }

  function writeFormatInfo(mat, ecLevel, maskPattern) {
    const size = mat.size;
    const fmt = computeFormatBits(ecLevel, maskPattern);

    // Vertical copy (left of top-left and bottom-left) + horizontal copy
    for (let i = 0; i < 15; i++) {
      const bit = ((fmt >>> i) & 1) === 1;
      // Vertical
      if (i < 6) {
        mat.modules[i][8] = bit ? 1 : 0;
      } else if (i < 8) {
        mat.modules[i + 1][8] = bit ? 1 : 0;
      } else {
        mat.modules[size - 15 + i][8] = bit ? 1 : 0;
      }
      // Horizontal
      if (i < 8) {
        mat.modules[8][size - 1 - i] = bit ? 1 : 0;
      } else if (i < 9) {
        mat.modules[8][15 - i] = bit ? 1 : 0;
      } else {
        mat.modules[8][14 - i] = bit ? 1 : 0;
      }
    }
  }

  function placeCodewords(mat, codewords) {
    const size = mat.size;
    let bitIdx = 0;
    const totalBits = codewords.length * 8;
    let up = true;

    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5; // Skip vertical timing column
      for (let vert = 0; vert < size; vert++) {
        const r = up ? (size - 1 - vert) : vert;
        for (let j = 0; j < 2; j++) {
          const c = right - j;
          if (!mat.isFunction[r][c]) {
            let dark = 0;
            if (bitIdx < totalBits) {
              const cw = codewords[bitIdx >>> 3];
              dark = (cw >>> (7 - (bitIdx & 7))) & 1;
              bitIdx++;
            }
            mat.modules[r][c] = dark;
          }
        }
      }
      up = !up;
    }
  }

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
      default: return false;
    }
  }

  function applyMask(mat, pattern) {
    const size = mat.size;
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (!mat.isFunction[r][c] && maskBit(pattern, r, c)) {
          mat.modules[r][c] ^= 1;
        }
      }
    }
  }

  function computePenalty(mat) {
    const size = mat.size;
    const m = mat.modules;
    let penalty = 0;

    // Rule 1: 5+ consecutive same-color modules in row/col
    for (let r = 0; r < size; r++) {
      let runColor = m[r][0], runLen = 1;
      for (let c = 1; c < size; c++) {
        if (m[r][c] === runColor) {
          runLen++;
        } else {
          if (runLen >= 5) penalty += 3 + (runLen - 5);
          runColor = m[r][c];
          runLen = 1;
        }
      }
      if (runLen >= 5) penalty += 3 + (runLen - 5);
    }
    for (let c = 0; c < size; c++) {
      let runColor = m[0][c], runLen = 1;
      for (let r = 1; r < size; r++) {
        if (m[r][c] === runColor) {
          runLen++;
        } else {
          if (runLen >= 5) penalty += 3 + (runLen - 5);
          runColor = m[r][c];
          runLen = 1;
        }
      }
      if (runLen >= 5) penalty += 3 + (runLen - 5);
    }

    // Rule 2: 2x2 blocks of same color
    for (let r = 0; r < size - 1; r++) {
      for (let c = 0; c < size - 1; c++) {
        const v = m[r][c];
        if (v === m[r][c + 1] && v === m[r + 1][c] && v === m[r + 1][c + 1]) {
          penalty += 3;
        }
      }
    }

    // Rule 3: 1:1:3:1:1 finder-like pattern (1011101 + 0000 on either side)
    const p1 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0];
    const p2 = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1];
    for (let r = 0; r < size; r++) {
      for (let c = 0; c <= size - 11; c++) {
        let m1 = true, m2 = true;
        for (let k = 0; k < 11; k++) {
          if (m[r][c + k] !== p1[k]) m1 = false;
          if (m[r][c + k] !== p2[k]) m2 = false;
          if (!m1 && !m2) break;
        }
        if (m1) penalty += 40;
        if (m2) penalty += 40;
      }
    }
    for (let c = 0; c < size; c++) {
      for (let r = 0; r <= size - 11; r++) {
        let m1 = true, m2 = true;
        for (let k = 0; k < 11; k++) {
          if (m[r + k][c] !== p1[k]) m1 = false;
          if (m[r + k][c] !== p2[k]) m2 = false;
          if (!m1 && !m2) break;
        }
        if (m1) penalty += 40;
        if (m2) penalty += 40;
      }
    }

    // Rule 4: proportion of dark modules
    let darkCount = 0;
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (m[r][c]) darkCount++;
      }
    }
    const pct = (darkCount * 100) / (size * size);
    const prev5 = Math.floor(pct / 5) * 5;
    const next5 = prev5 + 5;
    penalty += Math.min(Math.abs(prev5 - 50) / 5, Math.abs(next5 - 50) / 5) * 10;

    return penalty;
  }

  function encode(text, ecLevel) {
    let level = ecLevel || 'H';
    const bytes = utf8ToBytes(String(text || ''));
    let version = chooseVersion(bytes.length, level);
    if (!version && level === 'H') {
      level = 'M';
      version = chooseVersion(bytes.length, level);
    }
    if (!version) {
      throw new Error('QR payload exceeds supported Version 16 capacity (' + bytes.length + ' bytes)');
    }

    const spec = EC_TABLE[level][version];
    const codewords = buildDataStream(bytes, version, spec);
    const size = version * 4 + 17;

    let bestMask = 0;
    let bestPenalty = Infinity;
    let bestMatrix = null;

    for (let mask = 0; mask < 8; mask++) {
      const mat = createEmptyMatrix(size);
      drawFunctionPatterns(mat, version);
      placeCodewords(mat, codewords);
      applyMask(mat, mask);
      writeFormatInfo(mat, level, mask);
      const pen = computePenalty(mat);
      if (pen < bestPenalty) {
        bestPenalty = pen;
        bestMask = mask;
        bestMatrix = mat;
      }
    }

    return {
      version,
      ecLevel: level,
      maskPattern: bestMask,
      size,
      modules: bestMatrix.modules,
      isFunction: bestMatrix.isFunction
    };
  }

  function drawBloodDrop(ctx, cx, cy, radius) {
    // White padded circular/rounded backing so center emblem never blurs adjacent modules
    ctx.save();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(cx, cy, radius * 1.38, 0, Math.PI * 2);
    ctx.fill();

    // Subtle crisp border
    ctx.strokeStyle = '#FCE2E2';
    ctx.lineWidth = Math.max(1.5, radius * 0.12);
    ctx.stroke();

    // Red blood drop path
    const topY = cy - radius * 0.92;
    const botY = cy + radius * 0.85;
    const w = radius * 0.72;
    const grad = ctx.createLinearGradient(cx, topY, cx, botY);
    grad.addColorStop(0, '#E11D1D');
    grad.addColorStop(1, '#9F0202');
    ctx.fillStyle = grad;

    ctx.beginPath();
    ctx.moveTo(cx, topY);
    ctx.bezierCurveTo(
      cx + w * 0.65, cy - radius * 0.15,
      cx + w * 1.15, cy + radius * 0.25,
      cx + w * 0.92, cy + radius * 0.56
    );
    ctx.arc(cx, cy + radius * 0.26, w * 0.88, 0.22, Math.PI - 0.22, false);
    ctx.bezierCurveTo(
      cx - w * 1.15, cy + radius * 0.25,
      cx - w * 0.65, cy - radius * 0.15,
      cx, topY
    );
    ctx.closePath();
    ctx.fill();

    // Subtle highlight droplet glint
    ctx.fillStyle = 'rgba(255,255,255,0.45)';
    ctx.beginPath();
    ctx.ellipse(cx - radius * 0.24, cy + radius * 0.22, radius * 0.12, radius * 0.26, -0.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  /**
   * Render QR code onto a <canvas> with quiet zone and optional centered blood drop.
   */
  function renderToCanvas(canvas, text, options) {
    const opts = options || {};
    const ecLevel = opts.ecLevel || 'H';
    const qr = encode(text, ecLevel);
    const sizePx = opts.size || 280;
    const quietModules = opts.quietModules !== undefined ? opts.quietModules : 3;
    const totalModules = qr.size + quietModules * 2;
    const dpr = (typeof window !== 'undefined' && window.devicePixelRatio) ? Math.min(2, window.devicePixelRatio) : 2;
    const targetPx = Math.round(sizePx * dpr);
    const modPx = Math.max(2, Math.floor(targetPx / totalModules));
    const exactSize = modPx * totalModules;

    canvas.width = exactSize;
    canvas.height = exactSize;
    canvas.style.width = sizePx + 'px';
    canvas.style.height = sizePx + 'px';

    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, exactSize, exactSize);

    ctx.fillStyle = opts.darkColor || '#111111';
    for (let r = 0; r < qr.size; r++) {
      for (let c = 0; c < qr.size; c++) {
        if (qr.modules[r][c]) {
          ctx.fillRect(
            (c + quietModules) * modPx,
            (r + quietModules) * modPx,
            modPx,
            modPx
          );
        }
      }
    }

    // Center blood drop emblem (safe within 30% Level H error correction)
    if (opts.withBloodDrop !== false && qr.ecLevel === 'H') {
      const center = exactSize / 2;
      const dropRadius = Math.min(exactSize * 0.068, qr.size * modPx * 0.075);
      drawBloodDrop(ctx, center, center, dropRadius);
    }

    return qr;
  }

  /**
   * Build a high-res downloadable PNG data URL containing the pass card + unique QR code.
   */
  function buildDownloadablePassDataUrl(payload) {
    const canvas = document.createElement('canvas');
    const W = 720;
    const H = 860;
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext('2d');

    // Card background
    ctx.fillStyle = '#FFF7F7';
    ctx.fillRect(0, 0, W, H);

    // Top header band
    ctx.fillStyle = '#BC0202';
    ctx.fillRect(0, 0, W, 118);

    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 28px "Plus Jakarta Sans", system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('DONORPULSE HAEMOVIGILANCE PASS', W / 2, 54);
    ctx.font = '600 18px Inter, system-ui, sans-serif';
    ctx.fillStyle = '#FFE2E2';
    ctx.fillText('National Clinical Triage Fast-Track QR Attestation', W / 2, 88);

    // Donor Name & Blood Group
    ctx.textAlign = 'left';
    ctx.fillStyle = '#2C1810';
    ctx.font = 'bold 30px "Plus Jakarta Sans", system-ui, sans-serif';
    ctx.fillText(payload.donorName || 'Volunteer Donor', 54, 175);

    // Blood Group pill
    const bgLabel = (payload.bloodGroup || 'O-') + (payload.bloodGroup === 'O-' ? ' Universal Donor' : ' Verified Donor');
    ctx.font = 'bold 20px "Plus Jakarta Sans", system-ui, sans-serif';
    const bgW = ctx.measureText(bgLabel).width + 36;
    ctx.fillStyle = '#BC0202';
    roundRect(ctx, W - 54 - bgW, 144, bgW, 42, 12);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.textAlign = 'center';
    ctx.fillText(bgLabel, W - 54 - bgW / 2, 172);

    // White QR container card
    ctx.fillStyle = '#FFFFFF';
    roundRect(ctx, 85, 212, 550, 520, 28);
    ctx.fill();
    ctx.strokeStyle = '#E5D5C3';
    ctx.lineWidth = 3;
    ctx.stroke();

    // Render QR onto offscreen canvas and place centered inside card
    const qrCanvas = document.createElement('canvas');
    renderToCanvas(qrCanvas, payload.qrText, { size: 390, quietModules: 2, withBloodDrop: true });
    ctx.drawImage(qrCanvas, (W - 390) / 2, 238, 390, 390);

    // Card caption
    ctx.fillStyle = '#1C1412';
    ctx.textAlign = 'center';
    ctx.font = 'bold 22px "Plus Jakarta Sans", system-ui, sans-serif';
    ctx.fillText('BLOOD DONOR IDENTIFICATION PASS', W / 2, 668);
    ctx.fillStyle = '#6E554B';
    ctx.font = '500 16px Inter, system-ui, sans-serif';
    ctx.fillText('Scan for Emergency Medical & Blood Type Information', W / 2, 698);

    // Footer ID & Token
    ctx.fillStyle = '#BC0202';
    ctx.font = 'bold 20px monospace';
    ctx.fillText(`ID: ${payload.donorId}  •  TOKEN: ${payload.passToken}`, W / 2, 782);
    ctx.fillStyle = '#6E554B';
    ctx.font = '500 15px Inter, system-ui, sans-serif';
    ctx.fillText('Valid for 24h fast-track clinical triage • NABH Encrypted', W / 2, 818);

    return canvas.toDataURL('image/png');
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  const api = {
    encode,
    renderToCanvas,
    buildDownloadablePassDataUrl,
    rsComputeRemainder,
    computeFormatBits,
    computeVersionBits
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  global.DonorPulseQR = api;
})(typeof window !== 'undefined' ? window : globalThis);
