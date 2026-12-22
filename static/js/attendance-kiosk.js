(() => {
  "use strict";
  const kiosk = document.getElementById("kiosk");
  const RESULT_TIME = 6000;
  let current = null;
  let timer = null;

  const fields = () => [...kiosk.querySelectorAll("input[name=member_code], input[name=pin]")];
  const choose = (field) => { current = field; field.focus({ preventScroll: true }); };

  kiosk.addEventListener("focusin", (event) => {
    if (fields().includes(event.target)) current = event.target;
  });

  kiosk.addEventListener("click", (event) => {
    const key = event.target.closest("[data-key]")?.dataset.key;
    if (!key) return;
    const [code, pin] = fields();
    const field = current?.isConnected ? current : code;
    if (key === "clear") field.value = "";
    else if (key === "next") return choose(field === code ? pin : code);
    else if (field.value.length < field.maxLength) field.value += key;
    choose(field);
  });

  // The next person must not see the last one's result.
  document.addEventListener("htmx:afterSwap", () => {
    clearTimeout(timer);
    choose(fields()[0]);
    if (!kiosk.querySelector("[data-result], .errorlist")) return;
    timer = setTimeout(() => location.replace(location.href), RESULT_TIME);
  });

  // Somebody is typing already: do not reload under their fingers.
  const typing = () => clearTimeout(timer);
  kiosk.addEventListener("input", typing);
  kiosk.addEventListener("click", typing);
  choose(fields()[0]);
})();
