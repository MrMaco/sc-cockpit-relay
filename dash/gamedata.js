// SC Cockpit Relay: Read the game files from a plugin's page (crafting, missions, fleet, wikelo), as on the setup
// window's cards. One job reads them for every plugin at once (python -m bridge.scdata, POST /api/gamedata, which
// ends with GD01 in logs/setup.log); this waits for it (/api/job). The setup runs one job at a time: pressed while
// another runs, the setup says what it is still busy with. Served by the setup window (bridge/setup.py, PAGE_FILES).
"use strict";

window.GameFiles = (() => {
  const token = () => (document.querySelector('meta[name="setup-token"]') || {}).content || "";

  async function call(path, body) {
    const opts = body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Setup-Token": token() },
      body: JSON.stringify(body),
    };
    const r = await fetch(path, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `error ${r.status}`);
    return data;
  }

  /** Read the game files of a channel (none: the setup's) and wait until that is done; throws when it failed. */
  async function read(channel) {
    await call("/api/gamedata", { channel: channel || "" });
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      const { job } = await call("/api/job");
      if (job && !job.running) {
        if (job.rc !== 0) throw new Error(I18N.t("ms.read_failed"));
        return job;
      }
    }
  }

  /** The key on a page: off while reading, saying so; then done() (load the page again), or failed(message). */
  function wire(button, channelOf, done, failed) {
    button.addEventListener("click", async () => {
      const label = button.textContent;
      button.disabled = true;
      button.textContent = I18N.t("ms.reading");
      try {
        await read(channelOf());
        await done();
      } catch (err) {
        failed(err.message);
      } finally {
        button.disabled = false;
        button.textContent = label;
      }
    });
  }

  return { read, wire };
})();
