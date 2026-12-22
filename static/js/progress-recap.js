// Monthly recap card: drawn on a canvas, so it can be saved or shared as an image.
(() => {
  "use strict";

  const canvas = document.getElementById("recap-card");
  const card = JSON.parse(document.getElementById("recap-data").textContent);
  const paint = canvas.getContext("2d");
  const { width, height } = canvas;
  // The card keeps the dark brand look in both themes: it leaves the site as an image.
  const ink = { bg: "#0B0F14", surface: "#141A22", border: "#2A3441", text: "#F2F5F7", muted: "#9AA7B4", lime: "#C6FF00" };
  const heading = '"Bebas Neue", Impact, sans-serif';
  const body = "Inter, system-ui, sans-serif";

  const write = (text, x, y, font, fill, maxWidth) => {
    paint.font = font;
    paint.fillStyle = fill;
    paint.fillText(text, x, y, maxWidth);
  };
  const draw = () => {
    const sky = paint.createLinearGradient(0, 0, width, height);
    sky.addColorStop(0, ink.bg);
    sky.addColorStop(.65, ink.surface);
    sky.addColorStop(1, "#2B370B");
    paint.fillStyle = sky;
    paint.fillRect(0, 0, width, height);
    paint.fillStyle = ink.lime;
    paint.fillRect(80, 90, 90, 10);
    write(card.gym.toUpperCase(), 80, 170, `52px ${heading}`, ink.text, 920);
    write(card.month.toUpperCase(), 80, 330, `150px ${heading}`, ink.lime, 920);
    write(card.name ? `${card.name}'s month in the gym` : "A month in the gym", 80, 400, `36px ${body}`, ink.muted, 920);
    card.stats.forEach((stat, i) => {
      const x = 80 + (i % 2) * 470;
      const y = 470 + Math.floor(i / 2) * 300;
      paint.beginPath();
      paint.roundRect(x, y, 450, 270, 28);
      paint.fillStyle = ink.surface;
      paint.fill();
      paint.lineWidth = 2;
      paint.strokeStyle = ink.border;
      paint.stroke();
      write(stat.value, x + 36, y + 160, `140px ${heading}`, ink.text, 378);
      write(stat.label, x + 36, y + 222, `34px ${body}`, ink.muted, 378);
    });
    if (card.favourite) {
      write("Most logged exercise", 80, 1150, `32px ${body}`, ink.muted, 920);
      write(card.favourite.toUpperCase(), 80, 1222, `72px ${heading}`, ink.text, 920);
    }
  };

  draw();
  if (document.fonts) {
    Promise.all([document.fonts.load(`150px "Bebas Neue"`), document.fonts.load("36px Inter")]).then(draw, () => {});
  }

  const asFile = () => new Promise((resolve) => {
    canvas.toBlob((blob) => resolve(new File([blob], card.file, { type: "image/png" })), "image/png");
  });
  document.getElementById("recap-download").addEventListener("click", async () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await asFile());
    link.download = card.file;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });

  const share = document.getElementById("recap-share");
  const sample = new File([""], "card.png", { type: "image/png" });
  if (navigator.canShare?.({ files: [sample] })) {
    share.hidden = false;
    share.addEventListener("click", async () => {
      try {
        await navigator.share({ files: [await asFile()], title: `${card.month} recap` });
      } catch (error) {
        if (error.name !== "AbortError") window.gainz.toast("Sharing did not work. Download the image instead.");
      }
    });
  }
})();
