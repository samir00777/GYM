// Body map picker. Used wherever exercises/_body_map.html is included to choose a muscle.
(() => {
  "use strict";

  document.querySelectorAll("[data-body-map]").forEach((map) => {
    // The name of the muscle under the pointer, below the drawing.
    const label = map.querySelector("[data-map-name]");
    const show = (event) => {
      const shape = event.target.closest("[data-muscle]");
      if (label) label.textContent = shape ? shape.dataset.name : label.dataset.mapName;
    };
    map.addEventListener("pointerover", show);
    map.addEventListener("focusin", show);
    show({ target: map });

    // On a phone the figures lie side by side: start with the one that shows the muscle.
    const views = map.querySelector(".gf-body-views");
    const figure = map.querySelector(".on")?.closest("figure");
    if (figure) views.scrollLeft = figure.offsetLeft - views.offsetLeft;

    const shapes = [...map.querySelectorAll("[data-muscle][role=button]")];
    if (!shapes.length) return;
    const select = map.dataset.target ? document.getElementById(map.dataset.target) : null;

    const paint = (slug) => shapes.forEach((shape) => {
      const on = shape.dataset.muscle === slug;
      shape.classList.toggle("on", on);
      shape.setAttribute("aria-pressed", String(on));
    });
    const optionFor = (shape) => [...select.options].find((option) =>
      option.value === shape.dataset.muscle || option.text.trim() === shape.dataset.name);

    const pick = (shape) => {
      paint(shape.dataset.muscle);
      if (select) {
        const option = optionFor(shape);
        if (option) {
          select.value = option.value;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        }
      }
      map.dispatchEvent(new CustomEvent("gainz:muscle", {
        bubbles: true,
        detail: { slug: shape.dataset.muscle, name: shape.dataset.name },
      }));
    };

    map.addEventListener("click", (event) => {
      const shape = event.target.closest("[data-muscle]");
      if (shape) pick(shape);
    });
    map.addEventListener("keydown", (event) => {
      const shape = event.target.closest("[data-muscle]");
      if (!shape || !["Enter", " "].includes(event.key)) return;
      event.preventDefault();
      pick(shape);
    });

    if (select) {
      const syncFromSelect = () => {
        const chosen = shapes.find((shape) => optionFor(shape)?.selected);
        paint(chosen ? chosen.dataset.muscle : "");
      };
      select.addEventListener("change", syncFromSelect);
      syncFromSelect();
    }
  });

  // A name in the list lights up its muscle on the drawing.
  document.querySelectorAll("[data-lights]").forEach((link) => {
    const light = (on) => link.dataset.lights.split(" ").filter(Boolean).forEach((slug) => {
      document.querySelectorAll(`[data-body-map] [data-muscle="${slug}"]`).forEach((shape) => shape.classList.toggle("is-lit", on));
    });
    ["pointerenter", "focus"].forEach((name) => link.addEventListener(name, () => light(true)));
    ["pointerleave", "blur"].forEach((name) => link.addEventListener(name, () => light(false)));
  });
})();
