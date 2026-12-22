// Workout logger: last performance, rest timer, voice coach and offline sets.
(() => {
  "use strict";

  const root = document.querySelector("[data-logger]");
  if (!root) return;
  const find = (selector) => root.querySelector(selector);
  const session = Number(root.dataset.session);
  const data = JSON.parse(document.getElementById("logger-data").textContent);
  const form = document.getElementById("set-form");
  const { exercise, weight_kg: weight, reps, rir, rpe, set_type: setType, rest_seconds: rest, client_id: clientId } = form.elements;
  const queue = window.gainzSets;

  const newId = () => {
    if (crypto.randomUUID) return crypto.randomUUID();
    return [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  };
  const exerciseName = () => exercise.selectedOptions[0]?.text ?? "";
  const info = (id) => (data.exercises[id] ??= {});

  // Voice coach -------------------------------------------------------------------------
  const voiceButton = find("[data-voice]");
  let voiceOn = localStorage.getItem("gf-voice") === "on";
  const paintVoice = () => {
    voiceButton.setAttribute("aria-pressed", String(voiceOn));
    voiceButton.textContent = `Voice coach: ${voiceOn ? "on" : "off"}`;
  };
  const say = (text) => {
    if (!voiceOn || !("speechSynthesis" in window)) return;
    speechSynthesis.cancel();
    const words = new SpeechSynthesisUtterance(text);
    words.lang = "en-IN";
    speechSynthesis.speak(words);
  };
  if ("speechSynthesis" in window) {
    paintVoice();
    voiceButton.addEventListener("click", () => {
      voiceOn = !voiceOn;
      localStorage.setItem("gf-voice", voiceOn ? "on" : "off");
      paintVoice();
      if (voiceOn) say("Voice coach on.");
      else speechSynthesis.cancel();
    });
  } else voiceButton.hidden = true;

  // Sound. Browsers only allow it after a tap, which saving a set is. --------------------
  let audio = null;
  const unlockAudio = () => {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    audio ??= new Context();
    audio.resume();
  };
  const beep = (pitch, seconds) => {
    if (!audio || audio.state !== "running") return;
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(.25, audio.currentTime);
    volume.gain.exponentialRampToValueAtTime(.001, audio.currentTime + seconds);
    tone.connect(volume).connect(audio.destination);
    tone.start();
    tone.stop(audio.currentTime + seconds);
  };

  // Rest timer. The end time is kept, so a reload or a sleeping tab does not lose it. ----
  const panel = find("[data-rest]");
  const ring = panel.querySelector(".fill");
  const restKey = `gf-rest-${session}`;
  let timer = null;
  let lastSecond = null;
  const stopRest = () => {
    clearInterval(timer);
    timer = null;
    panel.hidden = true;
    panel.classList.remove("is-last");
    sessionStorage.removeItem(restKey);
  };
  const tick = (state) => {
    const left = Math.max(0, Math.ceil((state.ends - Date.now()) / 1000));
    panel.querySelector("[data-rest-left]").textContent = left;
    ring.setAttribute("stroke-dasharray", `${Math.min(100, (left * 100) / state.total)} 100`);
    panel.classList.toggle("is-last", left > 0 && left <= 3);
    if (left === lastSecond) return;
    lastSecond = left;
    if (left > 0 && left <= 3) {
      beep(660, .15);
      navigator.vibrate?.(80);
      say(String(left));
    } else if (left === 0) {
      stopRest();
      beep(990, .5);
      navigator.vibrate?.([200, 100, 200]);
      say(`Go. ${state.next}`);
      window.gainz.toast(`Rest is over. ${state.next}`);
    }
  };
  const runRest = (state) => {
    clearInterval(timer);
    lastSecond = null;
    sessionStorage.setItem(restKey, JSON.stringify(state));
    panel.querySelector("[data-rest-next]").textContent = state.next || "Rest";
    panel.hidden = false;
    timer = setInterval(() => tick(state), 200);
    tick(state);
  };
  const startRest = (seconds, next) => {
    if (seconds > 0) runRest({ ends: Date.now() + seconds * 1000, total: seconds, next });
  };
  panel.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    if ("restSkip" in button.dataset) return stopRest();
    const state = JSON.parse(sessionStorage.getItem(restKey));
    const change = Number(button.dataset.restAdd) * 1000;
    state.ends = Math.max(Date.now(), state.ends + change);
    state.total = Math.max(state.total, Math.ceil((state.ends - Date.now()) / 1000));
    return runRest(state);
  });
  const saved = JSON.parse(sessionStorage.getItem(restKey) || "null");
  if (saved && saved.ends > Date.now()) runRest(saved);

  // Picking an exercise shows the last time and fills in the suggested weight. -----------
  const planButtons = () => [...document.querySelectorAll("[data-pick]")];
  const paintExercise = () => {
    const id = exercise.value;
    planButtons().forEach((button) => button.toggleAttribute("aria-current", button.dataset.pick === id));
    const box = find("[data-last]");
    box.hidden = !id;
    if (!id) return;
    const past = info(id);
    find("[data-last-sets]").textContent = past.sets
      ? `Last time (${past.date}): ${past.sets.join("; ")}`
      : "No earlier workout with this exercise.";
    const notes = [];
    if (past.suggestion) notes.push(`Suggested today: ${past.suggestion} kg.`);
    if (past.best) notes.push(`Best estimated one-rep max: ${past.best} kg.`);
    find("[data-last-note]").textContent = notes.join(" ");
    weight.value = past.suggestion ?? "";
    reps.value = "";
    reps.placeholder = past.reps ?? "";
    rest.value = past.rest ?? data.rest;
    rir.value = "";
    rpe.value = "";
  };
  exercise.addEventListener("change", paintExercise);
  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-pick]");
    if (!button) return;
    exercise.value = button.dataset.pick;
    paintExercise();
    say(`${button.dataset.name}. ${button.dataset.sets} sets of ${reps.placeholder}.`);
    form.scrollIntoView({ block: "start", behavior: window.gainz.reducedMotion ? "auto" : "smooth" });
    weight.focus({ preventScroll: true });
  });

  // RIR or RPE, remembered on this phone. ------------------------------------------------
  const scaleButton = find("[data-swap-scale]");
  const paintScale = (scale) => {
    root.querySelectorAll("[data-scale]").forEach((field) => { field.hidden = field.dataset.scale !== scale; });
    (scale === "rir" ? rpe : rir).value = "";
    scaleButton.textContent = scale === "rir" ? "Use RPE instead of RIR" : "Use RIR instead of RPE";
    scaleButton.dataset.scaleNow = scale;
  };
  scaleButton.addEventListener("click", () => {
    const scale = scaleButton.dataset.scaleNow === "rir" ? "rpe" : "rir";
    localStorage.setItem("gf-effort", scale);
    paintScale(scale);
  });

  // After a set: new id, next exercise of the plan if this one is done, and rest. --------
  const afterSet = () => {
    const seconds = Number(rest.value);
    info(exercise.value).rest = seconds || undefined;
    clientId.value = newId();
    rir.value = "";
    rpe.value = "";
    let next = exerciseName();
    const line = planButtons().find((button) => button.dataset.pick === exercise.value);
    if (line && Number(line.dataset.done) < Number(line.dataset.sets)) {
      next += `, set ${Number(line.dataset.done) + 1} of ${line.dataset.sets}`;
    } else if (line) {
      const waiting = planButtons().find((button) => Number(button.dataset.done) < Number(button.dataset.sets));
      if (waiting) {
        exercise.value = waiting.dataset.pick;
        paintExercise();
        next = `${waiting.dataset.name}, set ${Number(waiting.dataset.done) + 1} of ${waiting.dataset.sets}`;
      } else next = "The plan is done";
    } else planButtons().forEach((button) => button.toggleAttribute("aria-current", false));
    say(`Rest ${seconds} seconds. Next: ${next}.`);
    startRest(seconds, `Next: ${next}`);
  };

  // Sets kept on the phone ---------------------------------------------------------------
  const waitingHere = () => queue.waiting().filter((row) => row.session === session);
  const paintWaiting = () => {
    const rows = waitingHere();
    const note = find("[data-pending]");
    note.hidden = !rows.length;
    note.textContent = rows.length === 1
      ? "1 set is kept on this phone. It is sent when you are back online."
      : `${rows.length} sets are kept on this phone. They are sent when you are back online.`;
    find("[data-waiting]").replaceChildren(...rows.map((row) => {
      const item = document.createElement("li");
      item.append(Object.assign(document.createElement("span"), { textContent: row.label }));
      item.append(Object.assign(document.createElement("span"), { className: "gf-chip is-warn", textContent: "Waiting" }));
      return item;
    }));
  };
  const queueSet = () => {
    queue.add({
      client_id: clientId.value,
      session,
      exercise: Number(exercise.value),
      set_type: setType.value,
      weight_kg: weight.value || null,
      reps: reps.value,
      rir: rir.value || null,
      rpe: rpe.value || null,
      label: `${exerciseName()}: ${weight.value ? `${weight.value} kg x ` : ""}${reps.value}${weight.value ? "" : " reps"}`,
    });
    paintWaiting();
  };
  const keepOnPhone = () => {
    if (!form.checkValidity()) return form.reportValidity();
    queueSet();
    const line = planButtons().find((button) => button.dataset.pick === exercise.value);
    if (line && setType.value !== "WARM_UP") line.dataset.done = Number(line.dataset.done) + 1;
    window.gainz.toast("You are offline. The set is kept on this phone.");
    return afterSet();
  };

  const owns = (event) => event.detail.requestConfig?.elt === form || event.target === form;
  let loggedOut = false;
  form.addEventListener("submit", unlockAudio, true);
  form.addEventListener("htmx:configRequest", (event) => {
    // The rest time is only sent, and so remembered, when it was changed.
    const usual = info(exercise.value).rest ?? data.rest;
    if (Number(rest.value) === Number(usual)) delete event.detail.parameters.rest_seconds;
  });
  form.addEventListener("htmx:beforeRequest", (event) => {
    loggedOut = false;
    if (navigator.onLine) return;
    event.preventDefault();
    keepOnPhone();
  });
  form.addEventListener("htmx:sendError", (event) => {
    event.stopPropagation(); // The set is safe, so main.js need not ask to try again.
    keepOnPhone();
  });
  document.addEventListener("htmx:beforeSwap", (event) => {
    if (!owns(event)) return;
    const address = event.detail.xhr.responseURL;
    if (address && new URL(address).pathname !== new URL(form.action).pathname) {
      loggedOut = true;
      event.detail.shouldSwap = false;
      queueSet();
      window.gainz.toast("You have been logged out. The set is kept on this phone. Log in to save it.");
    }
  });
  form.addEventListener("htmx:afterRequest", (event) => {
    if (loggedOut || !event.detail.successful) return;
    if (event.detail.xhr.getResponseHeader("HX-Retarget") === "#set-errors") {
      document.getElementById("set-errors").scrollIntoView({ block: "center" });
      return;
    }
    document.getElementById("set-errors").replaceChildren();
    afterSet();
  });

  document.addEventListener("gainz:synced", async () => {
    paintWaiting();
    const response = await fetch(location.href);
    if (!response.ok || response.redirected) return;
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    ["set-list", "session-totals", "session-plan"].forEach((id) => {
      const fresh = page.getElementById(id);
      document.getElementById(id).replaceWith(fresh);
      window.htmx.process(fresh);
    });
  });

  const finish = document.getElementById("finish-form");
  finish.addEventListener("submit", async (event) => {
    if (navigator.onLine && !waitingHere().length) {
      sessionStorage.removeItem(restKey);
      return;
    }
    event.preventDefault();
    await queue.flush();
    if (navigator.onLine && !waitingHere().length) finish.submit();
    else window.gainz.toast("You are offline. Finish the workout when you are back online. Your sets are safe on this phone.");
  });

  const elapsed = find("[data-elapsed]");
  setInterval(() => {
    elapsed.textContent = `${Math.floor((Date.now() - new Date(elapsed.dataset.elapsed)) / 60000)} min`;
  }, 10000);

  clientId.value = newId();
  paintScale(localStorage.getItem("gf-effort") === "rpe" ? "rpe" : "rir");
  paintExercise();
  paintWaiting();
})();
