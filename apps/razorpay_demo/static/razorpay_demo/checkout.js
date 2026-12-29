/* The dummy of https://checkout.razorpay.com/v1/checkout.js. It has the same words as the
   real script: new Razorpay(options), open(), on("payment.failed"), handler and
   modal.ondismiss. So static/js/billing-razorpay.js works with both of them. */
(() => {
  "use strict";
  const dialog = document.getElementById("rzp-window");
  if (!dialog) return;
  const find = (query, root = dialog) => root.querySelector(query);
  const all = (query, root = dialog) => [...root.querySelectorAll(query)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const wait = (ms) => new Promise((done) => setTimeout(done, calm ? Math.min(ms, 50) : ms));
  const cards = JSON.parse(document.getElementById("rzp-cards").textContent);
  const digits = (text) => text.replace(/\D/g, "");
  const wide = matchMedia("(min-width: 768px)");

  let options = {};       // what the site asked for
  let onFailed = null;    // the listener of "payment.failed"
  let paymentId = "";     // the try that is running
  let phone = "";
  let screen = "loading";
  let emi = null;         // the bank and months, while a card pays an EMI
  let run = 0;            // goes up with every new try, so late answers are ignored
  let isDone = true;

  // Screens

  const show = (name) => {
    screen = name;
    dialog.dataset.screenNow = name;
    all("[data-screen]").forEach((part) => { part.hidden = part.dataset.screen !== name; });
    const part = find(`[data-screen="${name}"]`);
    if (part.dataset.title) find("#rzp-title").textContent = part.dataset.title;
    if (name === "methods" && !wide.matches) showMenu();
    clocks.forEach(clearInterval);
    clocks.length = 0;
    if (name === "methods") startQr();
    const first = find("input:not([type=radio])", part);
    if (["contact", "otp"].includes(name)) first.focus();
    else find("#rzp-title").focus({ preventScroll: true });
  };

  // On a phone the list of ways comes first, then the chosen one fills the screen.
  const showMenu = () => { find(".rzp-methods").classList.remove("is-open"); dialog.dataset.panelOpen = ""; };

  const choose = (method) => {
    const panel = method === "emi" && emi ? "card" : method;
    all("[data-panel]").forEach((part) => { part.hidden = part.dataset.panel !== panel; });
    all("[data-method]").forEach((tab) => {
      if (tab.dataset.method === method) tab.setAttribute("aria-current", "true");
      else tab.removeAttribute("aria-current");
    });
    const note = find("[data-emi-choice]");
    note.hidden = !(method === "emi" && emi);
    if (emi) note.textContent = `${emi.bank}, ${emi.months} months`;
    find(".rzp-methods").classList.add("is-open");
    dialog.dataset.panelOpen = "yes";
    find(".rzp-panels").scrollTop = 0;
  };

  // Clocks: 12:00 for the QR, 05:00 for the app, 30 for a new OTP, 3 for the way back.

  const clocks = [];
  const countDown = (seconds, paint, end) => {
    paint(seconds);
    const clock = setInterval(() => {
      seconds -= 1;
      paint(seconds);
      if (seconds > 0) return;
      clearInterval(clock);
      end();
    }, 1000);
    clocks.push(clock);
  };
  const minutes = (seconds) => `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;

  const startQr = () => {
    const [code, fresh] = [find("[data-qr]"), find("[data-qr-new]")];
    code.classList.remove("is-old");
    fresh.hidden = true;
    countDown(720, (left) => { find("[data-qr-time]").textContent = minutes(left); }, () => {
      code.classList.add("is-old");
      fresh.hidden = false;
    });
  };

  // Talking to the dummy provider (views.py)

  const send = async (url, data) => {
    const body = new FormData();
    Object.entries(data).forEach(([name, value]) => body.append(name, value));
    const token = document.querySelector("[name=csrfmiddlewaretoken]").value;
    const answer = await fetch(url, { method: "POST", body, headers: { "X-CSRFToken": token } });
    return answer.json();
  };
  const OFFLINE = "The payment service did not answer. Please try again.";

  const complain = (form, text, name = "") => {
    find(".rzp-error", form).textContent = text;
    all(".is-wrong", form).forEach((field) => field.classList.remove("is-wrong"));
    const input = name && form.elements[name];
    if (input?.focus) { input.closest(".rzp-field").classList.add("is-wrong"); input.focus(); }
  };

  const start = async (method, data, form) => {
    const mine = ++run;
    if (form) complain(form, "");
    find("[data-processing]").textContent = "Connecting to your bank";
    show("processing");
    let answer;
    try {
      [answer] = await Promise.all([send(dialog.dataset.start, { ...data, method, order_id: options.order_id }), wait(1100)]);
    } catch {
      answer = { error: { description: OFFLINE } };
    }
    if (mine !== run) {
      // The window was closed in the meantime, so nobody will finish this one.
      if (answer.payment_id) send(`${dialog.dataset.start}${answer.payment_id}/`, { answer: "cancel" }).catch(() => {});
      return;
    }
    if (answer.is_paid) return leave();
    if (answer.error) {
      show("methods");
      choose(method);
      if (form) complain(form, answer.error.description, answer.error.field);
      else window.gainz?.toast(answer.error.description);
      return;
    }
    paymentId = answer.payment_id;
    all("[data-detail]").forEach((part) => { part.textContent = answer.detail; });
    if (answer.step === "collect") {
      find("[data-processing]").textContent = `Waiting for ${answer.detail}`;
      await wait(2600);
      if (mine === run) finish("");
      return;
    }
    show(answer.step);
    if (answer.step === "otp") askOtp();
    if (answer.step === "approve") countDown(300, (left) => { find("[data-approve-time]").textContent = minutes(left); }, () => finish("cancel"));
  };

  const finish = async (reply) => {
    const mine = run;
    find("[data-processing]").textContent = "Processing your payment";
    show("processing");
    let result;
    try {
      [result] = await Promise.all([send(`${dialog.dataset.start}${paymentId}/`, { answer: reply }), wait(1500)]);
    } catch {
      result = { error: { description: OFFLINE } };
    }
    if (mine !== run) return;
    if (result.status === "captured") return succeed(result.answer);
    paymentId = "";
    find("[data-reason]").textContent = result.error?.description || OFFLINE;
    show("failed");
    onFailed?.({ error: result.error });
  };

  const succeed = (answer) => {
    isDone = true;
    find("[data-payment-id]").textContent = answer.razorpay_payment_id;
    find("[data-now]").textContent = new Date().toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
    show("success");
    countDown(3, (left) => { find("[data-leave]").textContent = left; }, () => options.handler(answer));
  };

  // OTP

  const askOtp = () => {
    const form = find("[data-otp]");
    form.reset();
    complain(form, "");
    const again = find("[data-resend]");
    again.disabled = true;
    countDown(30, (left) => { find("[data-resend-time]").textContent = left ? `in ${left} s` : ""; }, () => { again.disabled = false; });
  };
  find("[data-resend]").addEventListener("click", () => {
    clocks.forEach(clearInterval);
    askOtp();
    find("[data-otp] input").focus();
  });
  find("[data-otp]").addEventListener("submit", (event) => {
    event.preventDefault();
    const code = digits(event.target.elements.otp.value);
    if (!code) return complain(event.target, "Enter the OTP.", "otp");
    finish(code);
  });

  // Contact details stay in this browser, the dummy does not need them.

  const setPhone = (text) => {
    phone = digits(text).slice(-10);
    if (!/^[6-9]\d{9}$/.test(phone)) phone = "";
    find("[data-phone]").textContent = phone ? `+91 ${phone.slice(0, 5)} ${phone.slice(5)}` : "";
    find("[data-contact]").elements.phone.value = phone;
  };
  find("[data-contact]").addEventListener("submit", (event) => {
    event.preventDefault();
    setPhone(event.target.elements.phone.value);
    if (!phone) return complain(event.target, "Enter a mobile number with 10 digits.", "phone");
    complain(event.target, "");
    openMethods();
  });

  // The card. Its number leaves the browser only when it is one of the test cards.

  const cardForm = find('[data-pay="card"]');
  const { number: cardNumber, expiry: cardExpiry, cvv: cardCvv, holder: cardHolder } = cardForm.elements;
  const testCard = () => cards.find((card) => digits(card.number) === digits(cardNumber.value));
  const guess = (number) => (/^4/.test(number) ? "Visa" : /^(5[1-5]|2[2-7])/.test(number) ? "Mastercard" : /^3[47]/.test(number) ? "Amex" : /^3[068]/.test(number) ? "Diners" : /^(6|8)/.test(number) ? "RuPay" : "");
  const paintCard = () => {
    const number = digits(cardNumber.value);
    const network = guess(number);
    find("em[data-card-network]", cardForm).textContent = network;
    find("span[data-card-network]", cardForm).textContent = network || "CARD";
    find(".rzp-card", cardForm).dataset.network = network;
    find("[data-card-number]").textContent = (number.padEnd(16, "•").match(/.{1,4}/g) || []).join(" ");
    find("[data-card-name]").textContent = cardHolder.value || "Your name";
    find("[data-card-expiry]").textContent = cardExpiry.value || "MM / YY";
  };
  cardNumber.addEventListener("input", () => { cardNumber.value = (digits(cardNumber.value).match(/.{1,4}/g) || []).join(" "); });
  cardExpiry.addEventListener("input", (event) => {
    let text = digits(cardExpiry.value).slice(0, 4);
    if (/^[2-9]$/.test(text)) text = `0${text}`;
    const goesBack = event.inputType === "deleteContentBackward";
    cardExpiry.value = text.length > 2 || (text.length === 2 && !goesBack) ? `${text.slice(0, 2)} / ${text.slice(2)}` : text;
  });
  cardForm.addEventListener("input", paintCard);
  cardForm.addEventListener("focusin", (event) => find(".rzp-card", cardForm).classList.toggle("is-turned", event.target === cardCvv));

  const cardProblem = () => {
    if (!testCard()) return ["Only the test cards work here. Never type a real card.", "number"];
    const [month, year] = [cardExpiry.value.slice(0, 2), cardExpiry.value.slice(-2)].map(Number);
    const now = new Date();
    if (digits(cardExpiry.value).length !== 4 || month < 1 || month > 12) return ["Enter the expiry as MM / YY.", "expiry"];
    if (new Date(2000 + year, month, 1) <= now) return ["This card has expired. Enter a later date.", "expiry"];
    if (!/^\d{3,4}$/.test(cardCvv.value)) return ["Enter 3 or 4 digits, for example 123.", "cvv"];
    return null;
  };

  // The buttons "Pay"

  const paid = {
    upi: (form) => ({ vpa: form.elements.vpa.value }),
    card: () => ({ number: digits(cardNumber.value), ...emi }),
    netbanking: (form) => ({ bank: find("[data-other-bank]").value || form.elements.bank.value }),
    wallet: (form) => ({ wallet: form.elements.wallet.value }),
    paylater: (form) => ({ provider: form.elements.provider.value }),
  };
  all("[data-pay]").forEach((form) => form.addEventListener("submit", (event) => {
    event.preventDefault();
    const kind = form.dataset.pay;
    const problem = kind === "card" && cardProblem();
    if (problem) return complain(form, ...problem);
    start(kind === "card" && emi ? "emi" : kind, paid[kind](form), form);
  }));
  find("[data-emi]").addEventListener("submit", (event) => {
    event.preventDefault();
    const { bank, months } = event.target.elements;
    emi = { bank: bank.value, months: months.value };
    choose("emi");
  });
  // A bank from the list and a bank from the tiles: only the last one counts.
  find("[data-other-bank]").addEventListener("change", (event) => {
    if (event.target.value) all('[data-panel="netbanking"] [type=radio]').forEach((radio) => { radio.checked = false; });
  });
  all('[data-panel="netbanking"] [type=radio]').forEach((radio) => radio.addEventListener("change", () => { find("[data-other-bank]").value = ""; }));

  // Opening and closing

  const openMethods = () => {
    show("methods");
    const wanted = options.prefill?.method || "upi";
    choose(find(`[data-method="${wanted}"]`) ? wanted : "upi");
    if (!wide.matches) showMenu();
  };

  // Tells the site that the window is closed without an answer.
  const leave = async () => {
    run += 1;
    isDone = true;
    clocks.forEach(clearInterval);
    if (paymentId) await send(`${dialog.dataset.start}${paymentId}/`, { answer: "cancel" }).catch(() => {});
    paymentId = "";
    dialog.classList.add("is-closing");
    await wait(220);
    dialog.classList.remove("is-closing");
    if (dialog.open) dialog.close();
    options.modal?.ondismiss?.();
  };
  const askExit = () => {
    if (screen === "success") return;
    find("[data-exit]").hidden = false;
    find("[data-stay]").focus();
  };
  const stay = () => { find("[data-exit]").hidden = true; find("#rzp-title").focus({ preventScroll: true }); };

  const goBack = () => {
    if (emi && find('[data-method="emi"]').getAttribute("aria-current")) { emi = null; return choose("emi"); }
    if (dialog.dataset.panelOpen && !wide.matches) { showMenu(); return; }
    if (phone) show("contact");
  };

  dialog.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    const { method, app, answer, go, fill, value, fillCard } = button.dataset;
    if (method) { emi = null; choose(method); }
    else if (app) start("upi", { app });
    else if (answer) finish(answer);
    else if (go === "methods") openMethods();
    // Not in the middle of a payment
    else if (go) { if (["methods", "failed"].includes(screen)) show(go); }
    else if (fill) { button.form.elements[fill].value = value; button.form.elements[fill].focus(); }
    else if (fillCard) {
      cardNumber.value = fillCard;
      cardExpiry.value = `12 / ${String(new Date().getFullYear() + 3).slice(2)}`;
      cardCvv.value = "123";
      cardHolder.value = "Test Member";
      paintCard();
    }
    else if (button.matches("[data-back]")) goBack();
    else if (button.matches("[data-close]")) askExit();
    else if (button.matches("[data-stay]")) stay();
    else if (button.matches("[data-leave-now]")) { find("[data-exit]").hidden = true; leave(); }
    else if (button.matches("[data-qr-new]")) startQr();
  });
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); if (find("[data-exit]").hidden) askExit(); else stay(); });
  // A second Esc closes the window without asking, browsers insist on that.
  dialog.addEventListener("close", () => { if (!isDone) leave(); });

  window.Razorpay = class {
    constructor(given) { this.options = given; }

    on(name, listener) { if (name === "payment.failed") this.failed = listener; }

    async open() {
      const mine = ++run;
      [options, onFailed, paymentId, emi, isDone] = [this.options, this.failed, "", null, false];
      all("form").forEach((form) => { form.reset(); if (find(".rzp-error", form)) complain(form, ""); });
      paintCard();
      setPhone(options.prefill?.contact || "");
      find("[data-exit]").hidden = true;
      dialog.showModal();
      show("loading");
      await wait(1000);
      if (mine !== run) return;
      if (phone) openMethods(); else show("contact");
    }
  };
})();
