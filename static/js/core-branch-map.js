(() => {
  "use strict";
  const box = document.getElementById("map");
  const map = L.map(box, { scrollWheelZoom: false });
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    // OpenStreetMap asks for the name of the website. It gets the domain, not the page.
    referrerPolicy: "strict-origin-when-cross-origin",
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  const pins = L.featureGroup().addTo(map);

  const draw = () => {
    const points = JSON.parse(document.getElementById("map-points").textContent);
    pins.clearLayers();
    box.hidden = points.length === 0;
    if (!points.length) return;
    points.forEach((point) => {
      const popup = document.createElement("div");
      const link = document.createElement("a");
      link.href = point.url;
      link.textContent = point.name;
      popup.append(link, document.createElement("br"), point.area);
      L.marker([point.lat, point.lng], { title: point.name, alt: point.name }).bindPopup(popup).addTo(pins);
    });
    map.invalidateSize();
    map.fitBounds(pins.getBounds(), { padding: [40, 40], maxZoom: 14 });
  };
  draw();
  document.body.addEventListener("htmx:afterSwap", (event) => { if (event.target.id === "results") draw(); });
})();
