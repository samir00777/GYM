// Line charts of dated values: <canvas data-chart="id of the json_script" data-unit data-label>.
// Points are [{date, value, average?}]. With an average, the line follows it and the single
// values become dots.
(() => {
  "use strict";

  const color = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--gf-${name}`).trim();
  const day = (time, extra = {}) => new Date(time).toLocaleDateString("en-IN", { day: "numeric", month: "short", ...extra });
  const canvases = [...document.querySelectorAll("canvas[data-chart]")];
  const charts = new Map();

  const draw = (canvas) => {
    const { chart: source, unit, label } = canvas.dataset;
    const points = JSON.parse(document.getElementById(source).textContent)
      .map((point) => ({ ...point, x: new Date(`${point.date}T00:00`).getTime() }));
    const averaged = points.some((point) => "average" in point);
    const line = {
      label: averaged ? `${label}, 7-day average` : label,
      data: points.map((point) => ({ x: point.x, y: averaged ? point.average : point.value })),
      borderColor: color("accent"),
      backgroundColor: color("accent"),
      borderWidth: 2,
      pointRadius: averaged ? 0 : 4,
      pointHoverRadius: 6,
      tension: .2,
      clip: 8,
    };
    const dots = {
      label,
      data: points.map((point) => ({ x: point.x, y: point.value })),
      showLine: false,
      clip: 8,
      borderColor: color("surface"),
      backgroundColor: color("text-muted"),
      pointRadius: 4,
      pointHoverRadius: 6,
    };
    const text = { color: color("text-muted") };
    charts.get(canvas)?.destroy();
    charts.set(canvas, new Chart(canvas, {
      type: "line",
      data: { datasets: averaged ? [line, dots] : [line] },
      options: {
        maintainAspectRatio: false,
        animation: window.gainz.reducedMotion ? false : undefined,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: averaged, align: "start", labels: { ...text, usePointStyle: true, boxHeight: 7 } },
          tooltip: {
            callbacks: {
              title: (items) => day(items[0].parsed.x, { year: "numeric" }),
              label: (item) => `${item.dataset.label}: ${item.parsed.y.toFixed(1)} ${unit}`,
            },
          },
        },
        scales: {
          x: { type: "linear", min: points[0].x, max: points[points.length - 1].x, grid: { display: false }, border: { color: color("border") }, ticks: { ...text, maxTicksLimit: 6, maxRotation: 0, callback: (value) => day(value) } },
          y: { grid: { color: color("border") }, border: { display: false }, ticks: { ...text, maxTicksLimit: 6, callback: (value) => `${value} ${unit}` } },
        },
      },
    }));
  };

  const drawAll = () => canvases.forEach(draw);
  drawAll();
  document.addEventListener("gainz:theme", drawAll);
})();
