(() => {
  "use strict";

  // One chart per <canvas data-chart="id of its json_script">.
  const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const font = { family: getComputedStyle(document.body).fontFamily, size: 12 };
  const muted = token("--text-color-muted");
  const main = token("--color-primary");
  const surface = token("--background-color-default");
  const rupees = (value, compact) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: compact ? 1 : 0,
      notation: compact ? "compact" : "standard",
    }).format(value);

  const tooltip = (label) => ({
    displayColors: false,
    backgroundColor: surface,
    borderColor: token("--border-color-default"),
    borderWidth: 1,
    titleColor: muted,
    bodyColor: token("--text-color-default"),
    titleFont: font,
    bodyFont: { ...font, size: 13, weight: 600 },
    padding: 10,
    callbacks: { label },
  });

  const pie = (data) => ({
    type: "pie",
    data: {
      labels: data.labels,
      datasets: [{
        data: data.values,
        backgroundColor: data.colours.map((number) => token(`--series-${number}`)),
        borderColor: surface,
        borderWidth: 2,
      }],
    },
    options: { plugins: { tooltip: tooltip((item) => rupees(item.parsed)) } },
  });

  const bar = (data, show) => ({
    type: "bar",
    data: {
      labels: data.labels,
      datasets: [{ data: data.values, backgroundColor: main, borderRadius: 4, borderSkipped: "start", maxBarThickness: 24 }],
    },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { tooltip: tooltip((item) => show(item.parsed.y)) },
      scales: {
        x: { grid: { display: false }, border: { display: false }, ticks: { color: muted, font, maxRotation: 0, autoSkipPadding: 12 } },
        y: { border: { display: false }, grid: { color: token("--border-color-subtle") }, ticks: { color: muted, font, precision: 0, maxTicksLimit: 5, callback: (value) => show(value, true) } },
      },
    },
  });

  const area = (data, show) => ({
    type: "line",
    data: {
      labels: data.labels,
      datasets: [{ data: data.values, borderColor: main, borderWidth: 2, backgroundColor: token("--color-primary-lighter"), fill: "origin", borderJoinStyle: "round", pointRadius: 0, pointHoverRadius: 5, pointBackgroundColor: main, pointBorderColor: surface, pointBorderWidth: 2 }],
    },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { tooltip: tooltip((item) => show(item.parsed.y)) },
      scales: {
        x: { grid: { display: false }, border: { display: false }, ticks: { color: muted, font, maxRotation: 0, autoSkipPadding: 30 } },
        y: { display: false },
      },
    },
  });

  document.querySelectorAll("canvas[data-chart]").forEach((canvas) => {
    const data = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
    const show = data.money === false ? (value) => value.toLocaleString("en-IN") : rupees;
    const config = { pie, bar, area }[data.type || "bar"](data, show);
    config.options.maintainAspectRatio = false;
    config.options.animation = still ? false : { duration: 500 };
    config.options.plugins.legend = { display: false };
    new Chart(canvas, config);
  });
})();
