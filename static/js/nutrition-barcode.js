// Barcode scanner: reads the code with the camera, then submits the look-up form.
(() => {
  "use strict";

  const box = document.getElementById("scanner");
  const form = document.getElementById("barcode-form");
  if (!window.Html5Qrcode || !navigator.mediaDevices?.getUserMedia) return;
  box.hidden = false;

  const [startButton, stopButton, status] = ["start", "stop", "status"].map((name) => box.querySelector(`[data-${name}]`));
  const formats = window.Html5QrcodeSupportedFormats;
  const scanner = new window.Html5Qrcode("scanner-view", {
    formatsToSupport: [formats.EAN_13, formats.EAN_8, formats.UPC_A, formats.UPC_E],
    verbose: false,
  });

  const show = (running, text) => {
    startButton.hidden = running;
    stopButton.hidden = !running;
    startButton.disabled = false;
    status.textContent = text;
  };
  const stop = async (text) => {
    if (scanner.isScanning) await scanner.stop();
    show(false, text);
  };

  startButton.addEventListener("click", async () => {
    startButton.disabled = true;
    try {
      await scanner.start({ facingMode: "environment" }, { fps: 10, qrbox: { width: 260, height: 140 } }, async (code) => {
        form.elements.code.value = code;
        await stop(`Found ${code}. The camera is off.`);
        form.requestSubmit();
      }, () => {});
      show(true, "Hold the bars inside the frame.");
    } catch {
      show(false, "The camera did not start. Allow it in your browser settings, or type the number.");
    }
  });
  stopButton.addEventListener("click", () => stop("The camera is off."));
  addEventListener("pagehide", () => stop("The camera is off."));
})();
