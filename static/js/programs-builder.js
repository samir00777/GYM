// Program builder: weeks, days and exercises in one form.
// Rows are renamed from their position on the page (weeks-0-days-1-exercises-2-sets),
// so adding, removing and moving never leaves a gap for Django's formsets.
(() => {
  "use strict";

  const form = document.getElementById("builder");
  if (!form) return;
  const weeksBox = form.querySelector("[data-weeks]");
  const weeksInput = form.querySelector("#id_duration_weeks");
  const daysInput = form.querySelector("#id_days_per_week");
  const MAX_FIELDS = 950; // Django refuses forms with more than 1,000 fields.

  const rows = (parent, name) => [...parent.querySelectorAll(`[data-${name}]`)];
  const blank = (name) => document.getElementById(`blank-${name}`).content.firstElementChild.cloneNode(true);
  const clamp = (input, low, high) => Math.min(high, Math.max(low, parseInt(input.value, 10) || low));

  const rename = (element, level, index) => {
    const pattern = new RegExp(`(${level}-)(?:\\d+|__[wde]__)(-)`);
    [element, ...element.querySelectorAll("[name], [id], [for]")].forEach((node) => {
      ["name", "id", "for"].forEach((attribute) => {
        const value = node.getAttribute(attribute);
        if (value) node.setAttribute(attribute, value.replace(pattern, `$1${index}$2`));
      });
    });
  };
  const count = (parent, name, total) => {
    [...parent.querySelectorAll(`[data-count="${name}"]`)][0].value = total;
  };

  const renumber = () => {
    const weeks = rows(weeksBox, "week");
    count(form, "weeks", weeks.length);
    weeks.forEach((week, w) => {
      rename(week, "weeks", w);
      week.querySelector("[data-week-number]").textContent = w + 1;
      const repeat = week.querySelector("[name$='-repeat']");
      if (w === 0) repeat.checked = false;
      week.classList.toggle("is-repeat", repeat.checked);
      const deload = week.querySelector("[name$='-is_deload']").checked;
      const days = rows(week, "day");
      count(week, "days", repeat.checked ? 0 : days.length);
      const note = repeat.checked ? "Repeats the last week you wrote" : `${days.length} day${days.length === 1 ? "" : "s"}`;
      week.querySelector("[data-week-note]").textContent = deload ? `${note}, deload` : note;
      days.forEach((day, d) => {
        rename(day, "days", d);
        day.querySelector("[data-day-number]").textContent = d + 1;
        const lines = rows(day, "line");
        count(day, "lines", lines.length);
        lines.forEach((line, e) => rename(line, "exercises", e));
      });
    });
  };

  const makeSortable = (day) => {
    if (window.Sortable) Sortable.create(day.querySelector("[data-lines]"), { handle: ".gf-b-handle", animation: 150, onEnd: renumber });
  };
  const addLine = (day) => {
    const line = blank("line");
    day.querySelector("[data-lines]").append(line);
    return line;
  };
  const addDay = (week) => {
    const day = blank("day");
    week.querySelector("[data-days]").append(day);
    addLine(day);
    makeSortable(day);
  };
  // Every week that has its own days gets as many as the details say.
  const fitDays = (week) => {
    const wanted = clamp(daysInput, 1, 7);
    const days = rows(week, "day");
    for (let i = days.length; i < wanted; i += 1) addDay(week);
    days.slice(wanted).forEach((day) => day.remove());
  };
  const fitWeeks = () => {
    const wanted = clamp(weeksInput, 1, Number(weeksInput.max) || 16);
    const weeks = rows(weeksBox, "week");
    for (let i = weeks.length; i < wanted; i += 1) {
      const week = blank("week");
      weeksBox.append(week);
      week.querySelector("[name$='-repeat']").checked = i > 0;
    }
    weeks.slice(wanted).forEach((week) => week.remove());
  };
  const fit = () => {
    fitWeeks();
    rows(weeksBox, "week").forEach((week) => {
      if (!week.querySelector("[name$='-repeat']").checked) fitDays(week);
    });
    renumber();
  };

  weeksInput.addEventListener("change", fit);
  daysInput.addEventListener("change", fit);

  // A week that stops repeating starts as a copy of the last week that was written.
  const copyLastWeek = (week) => {
    const weeks = rows(weeksBox, "week");
    const source = weeks.slice(0, weeks.indexOf(week)).reverse()
      .find((other) => !other.querySelector("[name$='-repeat']").checked);
    if (!source || rows(week, "day").length) return;
    rows(source, "day").forEach((day) => {
      const copy = day.cloneNode(true);
      const from = day.querySelectorAll("input, select");
      copy.querySelectorAll("input, select").forEach((field, i) => { field.value = from[i].value; });
      week.querySelector("[data-days]").append(copy);
      makeSortable(copy);
    });
  };

  form.addEventListener("change", (event) => {
    if (event.target.name?.endsWith("-repeat")) {
      const week = event.target.closest("[data-week]");
      if (!event.target.checked) {
        copyLastWeek(week);
        fitDays(week);
      }
      renumber();
    } else if (event.target.name?.endsWith("-is_deload")) renumber();
  });

  form.addEventListener("click", (event) => {
    const button = event.target.closest("button[type=button]");
    if (!button) return;
    const line = button.closest("[data-line]");
    if ("addLine" in button.dataset) {
      addLine(button.closest("[data-day]")).querySelector("select").focus();
    } else if ("removeLine" in button.dataset) {
      const day = line.closest("[data-day]");
      line.remove();
      day.querySelector("[data-add-line]").focus();
    } else if ("up" in button.dataset && line.previousElementSibling) {
      line.previousElementSibling.before(line);
      button.focus();
    } else if ("down" in button.dataset && line.nextElementSibling) {
      line.nextElementSibling.after(line);
      button.focus();
    }
    renumber();
  });

  // Blank optional fields and the days of repeated weeks are not sent.
  form.addEventListener("formdata", (event) => {
    const repeated = rows(weeksBox, "week")
      .map((week, w) => (week.classList.contains("is-repeat") ? `weeks-${w}-days-` : ""))
      .filter(Boolean);
    [...new Set(event.formData.keys())].forEach((name) => {
      const hidden = repeated.some((prefix) => name.startsWith(prefix) && !name.endsWith("FORMS"));
      if (hidden || (/-(target_rir|scaled_alternative|tempo|notes)$/.test(name) && !event.formData.get(name))) {
        event.formData.delete(name);
      }
    });
  });
  form.addEventListener("submit", (event) => {
    renumber();
    const tooBig = [...new FormData(form).keys()].length > MAX_FIELDS;
    const warning = form.querySelector("[data-too-big]");
    warning.hidden = !tooBig;
    if (tooBig) {
      event.preventDefault();
      warning.scrollIntoView({ block: "center" });
    }
  });

  rows(weeksBox, "day").forEach(makeSortable);
  fit();
})();
