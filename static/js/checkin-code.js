// Makes the changing check-in code on the phone, also without a connection.
// The same text as make_checkin_token() in apps/attendance/services.py.
(() => {
  "use strict";
  const STORE = "gf-checkin";
  const STEP = 30;

  // QR code, always version 3 (29 x 29), level M, mask 0: room for 61 characters.
  const SIZE = 29;
  const DATA = 44;
  const CHECK = 26;
  const FORMAT = 0b101010000010010;
  const LETTERS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:";

  const power = [];
  const log = [];
  for (let i = 0, value = 1; i < 255; i += 1) {
    power[i] = value;
    log[value] = i;
    value = value < 128 ? value << 1 : (value << 1) ^ 0x11d;
  }
  const times = (a, b) => (a && b ? power[(log[a] + log[b]) % 255] : 0);
  let generator = [1];
  for (let i = 0; i < CHECK; i += 1) {
    generator = [...generator, 0].map((value, at) => value ^ (at ? times(generator[at - 1], power[i]) : 0));
  }

  const codewords = (text) => {
    let bits = "0010" + text.length.toString(2).padStart(9, "0");
    for (let i = 0; i < text.length; i += 2) {
      const [a, b] = [LETTERS.indexOf(text[i]), LETTERS.indexOf(text[i + 1])];
      bits += i + 1 < text.length ? (a * 45 + b).toString(2).padStart(11, "0") : a.toString(2).padStart(6, "0");
    }
    bits += "0000";
    bits = bits.padEnd(Math.ceil(bits.length / 8) * 8, "0");
    const data = bits.match(/.{8}/g).map((byte) => parseInt(byte, 2));
    for (let i = 0; data.length < DATA; i += 1) data.push(i % 2 ? 0x11 : 0xec);
    const rest = [...data, ...Array(CHECK).fill(0)];
    for (let i = 0; i < DATA; i += 1) {
      const factor = rest[i];
      generator.forEach((value, at) => { rest[i + at] ^= times(value, factor); });
    }
    return [...data, ...rest.slice(DATA)];
  };

  const matrix = (text) => {
    const grid = Array.from({ length: SIZE }, () => Array(SIZE).fill(null));
    [[0, 0], [0, SIZE - 7], [SIZE - 7, 0]].forEach(([top, left]) => {
      for (let r = -1; r <= 7; r += 1) {
        for (let c = -1; c <= 7; c += 1) {
          if (grid[top + r]?.[left + c] === undefined) continue;
          const ring = Math.max(Math.abs(r - 3), Math.abs(c - 3));
          grid[top + r][left + c] = ring !== 2 && ring !== 4;
        }
      }
    });
    for (let r = -2; r <= 2; r += 1) {
      for (let c = -2; c <= 2; c += 1) grid[22 + r][22 + c] = Math.max(Math.abs(r), Math.abs(c)) !== 1;
    }
    for (let i = 8; i < SIZE - 8; i += 1) grid[6][i] = grid[i][6] = i % 2 === 0;
    for (let i = 0; i < 15; i += 1) {
      const dark = Boolean((FORMAT >> i) & 1);
      grid[i < 6 ? i : i < 8 ? i + 1 : SIZE - 15 + i][8] = dark;
      grid[8][i < 8 ? SIZE - 1 - i : i === 8 ? 7 : 14 - i] = dark;
    }
    grid[SIZE - 8][8] = true;

    const words = codewords(text);
    let at = 0;
    let up = true;
    for (let right = SIZE - 1; right > 0; right -= 2) {
      if (right === 6) right = 5;
      for (let i = 0; i < SIZE; i += 1) {
        const row = up ? SIZE - 1 - i : i;
        for (const column of [right, right - 1]) {
          if (grid[row][column] !== null) continue;
          const dark = ((words[at >> 3] ?? 0) >> (7 - (at % 8))) & 1;
          grid[row][column] = Boolean(dark) !== ((row + column) % 2 === 0);
          at += 1;
        }
      }
      up = !up;
    }
    return grid;
  };

  const BASE32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const makeText = async ({ member, key }, step) => {
    const bytes = new TextEncoder();
    const secret = await crypto.subtle.importKey("raw", bytes.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    const digest = new Uint8Array(await crypto.subtle.sign("HMAC", secret, bytes.encode(`${member}.${step}`)));
    const bits = [...digest.slice(0, 10)].map((byte) => byte.toString(2).padStart(8, "0")).join("");
    const signature = bits.match(/.{5}/g).map((five) => BASE32[parseInt(five, 2)]).join("");
    return `GFQ1.${member}.${step}.${signature}`;
  };

  const draw = (box, text) => {
    const path = matrix(text)
      .flatMap((row, r) => row.map((dark, c) => (dark ? `M${c + 4} ${r + 4}h1v1h-1z` : "")))
      .join("");
    box.innerHTML = `<svg class="gf-qr" viewBox="0 0 ${SIZE + 8} ${SIZE + 8}" width="280" height="280" role="img" aria-label="Your check-in code" shape-rendering="crispEdges"><path fill="#fff" d="M0 0h${SIZE + 8}v${SIZE + 8}H0z"/><path fill="#000" d="${path}"/></svg><div class="gf-code-time" aria-hidden="true"><i></i></div>`;
  };

  const boxes = [...document.querySelectorAll("[data-checkin-code]")];
  const fresh = boxes.find((box) => box.dataset.key);
  let account = null;
  if (fresh) {
    // The clock of a phone can be wrong, the one of the server is not.
    const { member, key, now } = fresh.dataset;
    account = { member, key, ahead: Math.round(Date.now() / 1000) - Number(now) };
  } else {
    try {
      account = JSON.parse(localStorage.getItem(STORE));
    } catch { /* Nothing useful is stored. */ }
  }
  if (!account || !boxes.length) return;

  if (!globalThis.crypto?.subtle) {
    // Without HTTPS the browser cannot sign, so the server sends the pictures.
    setInterval(() => boxes.forEach((box) => {
      const picture = box.querySelector("img");
      if (picture) picture.src = `${picture.src.split("?")[0]}?${Date.now()}`;
    }), 20000);
    return;
  }
  if (fresh) localStorage.setItem(STORE, JSON.stringify(account));

  let shown = null;
  const tick = async () => {
    const now = Date.now() / 1000 - account.ahead;
    const step = Math.floor(now / STEP);
    if (step !== shown) {
      shown = step;
      const text = await makeText(account, step);
      boxes.forEach((box) => draw(box, text));
      document.querySelectorAll("[data-checkin-offline]").forEach((section) => { section.hidden = false; });
    }
    const left = 1 - (now % STEP) / STEP;
    boxes.forEach((box) => { box.querySelector(".gf-code-time i").style.transform = `scaleX(${left})`; });
  };
  tick();
  setInterval(tick, 1000);
})();
