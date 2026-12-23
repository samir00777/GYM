(() => {
  "use strict";
  const box = document.getElementById("scanner");
  const status = document.getElementById("scanner-status");
  const start = document.getElementById("scanner-start");
  const SAME_CODE_PAUSE = 5000;
  let last = { who: "", at: 0 };

  // The camera reads a code many times a second, and the code changes every 30 seconds.
  // Without the pause the member would be checked out again at once.
  const onScan = (token) => {
    const now = Date.now();
    const who = token.startsWith("GFQ1.") ? token.split(".")[1] : token;
    const isRepeat = who === last.who && now - last.at < SAME_CODE_PAUSE;
    last = { who, at: now };
    if (isRepeat) return;
    navigator.vibrate?.(80);
    htmx.ajax("POST", box.dataset.url, { target: "#result", swap: "innerHTML", values: { token } });
  };

  start.addEventListener("click", async () => {
    start.disabled = true;
    status.textContent = "Starting the camera.";
    try {
      const reader = new Html5Qrcode("scanner");
      await reader.start({ facingMode: "environment" }, { fps: 10, qrbox: 240 }, onScan, () => {});
      status.textContent = "The camera is on.";
      start.hidden = true;
    } catch {
      status.textContent = "The camera did not start. Allow the camera in the browser, or enter the code by hand.";
      start.disabled = false;
    }
  });
})();
