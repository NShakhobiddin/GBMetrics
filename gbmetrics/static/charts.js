// Chart.js uchun kichik yordamchilar (ranglar CSS o'zgaruvchilaridan olinadi)
(function () {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const palette = () => ["--c1", "--c2", "--c3", "--c4", "--c5"].map(css);
  const fmtDay = (s) => { const [, mo, d] = s.split("-"); return `${d}.${mo}`; };

  function base(type, labels, datasets, opts = {}) {
    if (!window.Chart) return null;
    Chart.defaults.color = css("--muted");
    Chart.defaults.borderColor = css("--border");
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    return {
      type,
      data: { labels, datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: datasets.length > 1, labels: { boxWidth: 10, boxHeight: 10 } } },
        scales: type === "doughnut" ? {} : {
          x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 10 } },
          y: { beginAtZero: true, ticks: { precision: 0 } },
        },
        ...opts,
      },
    };
  }

  window.GBChart = {
    line(id, labels, series) {
      const el = document.getElementById(id); if (!el) return;
      const p = palette();
      const ds = series.map((s, i) => ({
        label: s.name, data: s.values, borderColor: p[i % p.length], backgroundColor: p[i % p.length],
        borderWidth: 2, pointRadius: 0, tension: 0.25,
      }));
      new Chart(el, base("line", labels.map(fmtDay), ds));
    },
    bars(id, labels, series, { days = true, horizontal = false } = {}) {
      const el = document.getElementById(id); if (!el) return;
      const p = palette();
      const ds = series.map((s, i) => ({
        label: s.name, data: s.values, backgroundColor: p[i % p.length], borderRadius: 3, maxBarThickness: 28,
      }));
      new Chart(el, base("bar", days ? labels.map(fmtDay) : labels, ds, horizontal ? { indexAxis: "y" } : {}));
    },
    doughnut(id, labels, values) {
      const el = document.getElementById(id); if (!el) return;
      const p = palette().concat([css("--muted")]);
      new Chart(el, base("doughnut", labels, [{ data: values, backgroundColor: p, borderWidth: 0 }], {
        plugins: { legend: { display: true, position: "right", labels: { boxWidth: 10 } } }, cutout: "62%",
      }));
    },
  };
})();
