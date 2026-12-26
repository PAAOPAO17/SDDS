// reads the player's own queue (only titles, artists, covers) and tells it when it changes
(() => {
  if (window.__pdUpNext) clearInterval(window.__pdUpNext);
  let last = "", at = 0, sel = "", ms0 = "", since = 0;
  const raw = x => x && (x.playlistPanelVideoRenderer || x.playlistPanelVideoWrapperRenderer?.primaryRenderer?.playlistPanelVideoRenderer);
  const song = x => {
    const r = raw(x);
    if (!r || !r.videoId) return null;
    const th = r.thumbnail?.thumbnails || [], im = th.find(t => t.width >= 300) || th[th.length - 1], tx = o => (o?.runs || []).map(a => a.text).join("");
    return { id: r.videoId, t: tx(r.title), a: tx(r.longBylineText).split(" • ")[0], i: im ? im.url.replace(/^\/\//, "https://") : "" };
  };
  const look = () => {
    let q; try { q = document.querySelector("ytmusic-player-queue").getState().queue; } catch (e) { return; }
    const L = q.items || [], f = L.findIndex(x => raw(x)?.selected), n = f >= 0 ? f : q.selectedItemIndex, m = navigator.mediaSession.metadata;
    if (!(n >= 0) || !L[n] || !m || !m.title) return;
    const all = L.concat(q.autoplay === false ? [] : q.automixItems || []), cur = song(L[n]), now = Date.now();
    if (!cur) return;
    // the queue moves a moment before the player shows the new song's name: wait for the name
    if (cur.id !== sel) { sel = cur.id; since = now; }
    if (m.title + m.artist === ms0 && now - since < 3000 && since && last) { if (JSON.parse(last).cur.id !== cur.id) return; }
    ms0 = m.title + m.artist;
    const d = { t: m.title, a: m.artist, cur, prev: n > 0 ? song(all[n - 1]) : null, next: [song(all[n + 1]), song(all[n + 2])].filter(Boolean) }, s = JSON.stringify(d);
    if (s === last && now - at < 10000) return;
    last = s; at = now; postMessage({ pdUpNext: d }, location.origin);
  };
  window.__pdUpNext = setInterval(look, 700); look();
})();
