// Sets logged without a connection wait in localStorage until the server has them.
// Every set carries its own client_id, so sending one twice saves it once.
(() => {
  "use strict";

  const { member, url } = document.currentScript.dataset;
  const key = `gf-sets-${member}`;

  const read = () => {
    try {
      const rows = JSON.parse(localStorage.getItem(key));
      return Array.isArray(rows) ? rows : [];
    } catch {
      return [];
    }
  };
  const write = (rows) => localStorage.setItem(key, JSON.stringify(rows));

  const send = async () => {
    const batch = read().slice(0, 500);
    if (!batch.length || !navigator.onLine) return;
    const headers = JSON.parse(document.body.getAttribute("hx-headers"));
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...headers },
      body: JSON.stringify({ sets: batch }),
    });
    // A redirect means the login has ended. The sets stay here for the next visit.
    if (!response.ok || response.redirected) throw new Error("not saved");
    const { saved, rejected, records } = await response.json();
    const done = new Set([...saved, ...rejected.map((row) => row.client_id)]);
    write(read().filter((row) => !done.has(row.client_id)));
    if (saved.length) window.gainz.toast(`${saved.length} set${saved.length === 1 ? "" : "s"} from this phone saved.`);
    if (records) window.gainz.confetti();
    rejected.forEach((row) => window.gainz.toast(`A set could not be saved. ${row.error}`));
    document.dispatchEvent(new CustomEvent("gainz:synced"));
  };

  let running = null;
  const flush = () => {
    running ??= send().catch(() => {}).finally(() => { running = null; });
    return running;
  };

  window.gainzSets = {
    waiting: read,
    add: (row) => write([...read(), row]),
    flush,
  };
  addEventListener("online", flush);
  flush();
})();
