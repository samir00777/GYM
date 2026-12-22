(() => {
  "use strict";

  // One bar chart per <canvas data-chart="id of its json_script">.
  const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const build = (canvas, animate) => {
    const data = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
    const muted = colour("--gf-text-muted");
    const format = (value) => data.money
      ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(value)
      : value.toLocaleString("en-IN");
    return new Chart(canvas, {
      type: "bar",
      data: { labels: data.labels, datasets: [{ label: data.name, data: data.values, backgroundColor: colour("--gf-accent"), borderRadius: 4, borderSkipped: "bottom", maxBarThickness: 32 }] },
      options: {
        maintainAspectRatio: false,
        animation: animate ? { duration: 600 } : false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { displayColors: false, callbacks: { label: (item) => `${data.name}: ${format(item.parsed.y)}` } } },
        scales: {
          x: { grid: { display: false }, ticks: { color: muted, maxRotation: 0, autoSkipPadding: 12 } },
          y: { beginAtZero: true, border: { display: false }, grid: { color: colour("--gf-border") }, ticks: { color: muted, precision: 0, maxTicksLimit: 5, callback: format } },
        },
      },
    });
  };

  let charts = [];
  const draw = (animate) => {
    charts.forEach((chart) => chart.destroy());
    charts = [...document.querySelectorAll("canvas[data-chart]")].map((canvas) => build(canvas, animate));
  };
  document.addEventListener("gainz:theme", () => draw(false));
  draw(!window.gainz.reducedMotion);
})();
