addEventListener("message", e => {
  if (e.source === window && e.origin === location.origin && e.data && e.data.pdUpNext) try { chrome.runtime.sendMessage({ pdUpNext: e.data.pdUpNext }); } catch (x) {}   // after an update of the extension the old copy can no longer send
});
