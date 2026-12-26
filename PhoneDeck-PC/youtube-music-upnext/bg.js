// passes the small "before / after" list on to PhoneDeck on this PC
chrome.runtime.onMessage.addListener((m, from) => {
  if (from.id !== chrome.runtime.id || !m || !m.pdUpNext) return;
  fetch("http://localhost:38765/api/x/upnext", { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify(m.pdUpNext) }).catch(() => {});
});
// a YouTube Music tab that is already open works at once, without reloading it (and stopping the song)
chrome.runtime.onInstalled.addListener(async () => {
  for (const t of await chrome.tabs.query({ url: "https://music.youtube.com/*" })) {
    try {
      await chrome.scripting.executeScript({ target: { tabId: t.id }, files: ["relay.js"] });
      await chrome.scripting.executeScript({ target: { tabId: t.id }, files: ["page.js"], world: "MAIN" });
    } catch (e) {}
  }
});
