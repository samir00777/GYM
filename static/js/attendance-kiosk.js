(() => {
  "use strict";
  const kiosk = document.getElementById("kiosk");
  const box = document.getElementById("scanner");
  const status = document.getElementById("scanner-status");
  const start = document.getElementById("scanner-start");
  const ANSWER_TIME = 4000;
  const TYPING_TIME = 30000;
  const SAME_CODE_PAUSE = 8000;
  let current = null;
  let timer = null;
  let last = { who: "", at: 0 };

  const fields = () => [...kiosk.querySelectorAll("input[name=member_code], input[name=pin]")];
  const choose = (field) => { current = field; field.focus({ preventScroll: true }); };
  const answer = () => kiosk.querySelector("[data-result]");

  // The next person must not see the answer or the digits of the last one.
  const empty = () => htmx.ajax("GET", box.dataset.url, { target: "#kiosk", swap: "innerHTML" });
  const later = (time) => {
    clearTimeout(timer);
    timer = setTimeout(empty, time);
  };

  kiosk.addEventListener("focusin", (event) => {
    if (fields().includes(event.target)) current = event.target;
  });
  kiosk.addEventListener("click", (event) => {
    if (answer()) return void empty();
    const key = event.target.closest("[data-key]")?.dataset.key;
    if (!key) return;
    later(TYPING_TIME);
    const [code, pin] = fields();
    const field = current?.isConnected ? current : code;
    if (key === "clear") field.value = "";
    else if (key === "next") return void choose(field === code ? pin : code);
    else if (field.value.length < field.maxLength) field.value += key;
    choose(field);
  });
  kiosk.addEventListener("input", () => later(TYPING_TIME));
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.target !== kiosk) return;
    clearTimeout(timer);
    choose(fields()[0]);
    if (answer()) later(ANSWER_TIME);
    else if (kiosk.querySelector(".errorlist")) later(TYPING_TIME);
  });
  choose(fields()[0]);

  // The camera reads a code many times a second, and the code changes every 30 seconds.
  // Without the pause a phone that stays in front of the camera would check out again.
  const onScan = (token) => {
    const now = Date.now();
    const who = token.startsWith("GFQ1.") ? token.split(".")[1] : token;
    const isRepeat = who === last.who && now - last.at < SAME_CODE_PAUSE;
    last = { who, at: now };
    if (isRepeat || answer()) return;
    htmx.ajax("POST", box.dataset.url, { target: "#kiosk", swap: "innerHTML", values: { token } });
  };
  const startCamera = async () => {
    start.hidden = true;
    try {
      const reader = new Html5Qrcode("scanner");
      await reader.start({ facingMode: "user" }, { fps: 10, qrbox: 240 }, onScan, () => {});
      localStorage.setItem("gf-kiosk-camera", "on");
    } catch {
      box.replaceChildren();
      start.hidden = false;
      status.textContent = "The camera did not start. Allow it in the browser, or type the number and PIN.";
    }
  };
  start.addEventListener("click", startCamera);
  if (localStorage.getItem("gf-kiosk-camera")) startCamera();
})();
