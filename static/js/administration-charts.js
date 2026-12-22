(() => {
  "use strict";

  // One bar chart per <canvas data-chart="id of its json_script">.
  const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const charts = [...document.querySelectorAll("canvas[data-chart]")].map((canvas) => {
    const data = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
    const format = (value) => data.money
      ? new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(value)
      : value.toLocaleString("en-IN");
    return new Chart(canvas, {
      type: "bar",
      data: { labels: data.labels, datasets: [{ label: data.name, data: data.values, borderRadius: 4, borderSkipped: "bottom", maxBarThickness: 32 }] },
      options: {
        maintainAspectRatio: false,
        animation: window.gainz.reducedMotion ? false : { duration: 600 },
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { displayColors: false, callbacks: { label: (item) => `${data.name}: ${format(item.parsed.y)}` } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 12 } },
          y: { beginAtZero: true, border: { display: false }, ticks: { precision: 0, maxTicksLimit: 5, callback: format } },
        },
      },
    });
  });

  const paint = () => charts.forEach((chart) => {
    chart.data.datasets[0].backgroundColor = colour("--gf-accent");
    chart.options.scales.x.ticks.color = colour("--gf-text-muted");
    chart.options.scales.y.ticks.color = colour("--gf-text-muted");
    chart.options.scales.y.grid = { color: colour("--gf-border") };
    chart.update("none");
  });
  document.addEventListener("gainz:theme", paint);
  paint();
})();
