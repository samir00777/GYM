// Lead board: drag a card, or pick a step in its list, to change the status.
(() => {
  "use strict";
  const board = document.getElementById("lead-board");
  if (!board) return;

  const refresh = () => board.querySelectorAll("[data-column]").forEach((list) => {
    const section = list.closest("section");
    const count = section.querySelector("[data-total]");
    count.textContent = Number(count.dataset.hidden) + list.children.length;
    section.querySelector("[data-empty]").hidden = list.children.length > 0;
  });

  const save = (card, status, undo) => {
    refresh();
    card.querySelector("select").value = status;
    fetch(card.dataset.url, {
      method: "POST",
      headers: { "X-CSRFToken": board.dataset.csrf, "HX-Request": "true" },
      body: new URLSearchParams({ status }),
    }).then((response) => {
      if (!response.ok) throw new Error(response.status);
      window.gainz.toast(JSON.parse(response.headers.get("HX-Trigger"))["gainz:toast"]);
    }).catch(() => {
      undo();
      refresh();
      window.gainz.toast("The lead was not moved. Check your connection and try again.");
    });
  };

  const putBack = (card, list, next) => () => {
    list.insertBefore(card, next && next.parentElement === list ? next : null);
    card.querySelector("select").value = list.dataset.column;
  };

  board.querySelectorAll("[data-column]").forEach((list) => {
    let next = null;
    new Sortable(list, {
      group: "leads",
      animation: window.gainz.reducedMotion ? 0 : 150,
      delay: 200,
      delayOnTouchOnly: true,
      filter: "select, a",
      preventOnFilter: false,
      onStart: (event) => { next = event.item.nextElementSibling; },
      onAdd: (event) => save(event.item, event.to.dataset.column, putBack(event.item, event.from, null)),
      onUpdate: (event) => list.insertBefore(event.item, next),
    });
  });

  board.addEventListener("change", (event) => {
    const select = event.target.closest("select[data-move]");
    if (!select) return;
    const card = select.closest("[data-url]");
    const from = card.parentElement;
    const undo = putBack(card, from, card.nextElementSibling);
    board.querySelector(`[data-column="${select.value}"]`).prepend(card);
    save(card, select.value, undo);
    select.focus();
  });
})();
