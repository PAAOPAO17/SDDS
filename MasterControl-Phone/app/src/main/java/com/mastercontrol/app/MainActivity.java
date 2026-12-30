package com.mastercontrol.app;

import android.Manifest;
import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import androidx.webkit.JavaScriptReplyProxy;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/** The PC's own Master Control pages, full screen, with what a browser can't give them inside an app (see assets/bridge.js). */
public final class MainActivity extends Activity {
    private static final int FILES = 1, ASK = 2, NOTE = 3;
    private String origin; private MasterWebView web; private Fingerprint finger; private View offline; private boolean failed; private long died; private Updater updater;
    private ValueCallback<Uri[]> picked; private PermissionRequest asked;

    static SharedPreferences prefs(Context c) { return c.getSharedPreferences("app", MODE_PRIVATE); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        origin = prefs(this).getString("address", null);
        if (origin == null) { startActivity(new Intent(this, SetupActivity.class)); finish(); return; }
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) || !WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            Toast.makeText(this, R.string.old_webview, Toast.LENGTH_LONG).show(); finish(); return;
        }
        setContentView(R.layout.main);
        getWindow().setDecorFitsSystemWindows(false); fullScreen();
        // the keyboard: the page shrinks above it, as in Chrome
        findViewById(R.id.root).setOnApplyWindowInsetsListener((v, in) -> { Insets k = in.getInsets(WindowInsets.Type.ime()); v.setPadding(0, 0, 0, k.bottom); return in; });
        finger = new Fingerprint(this, prefs(this));
        offline = findViewById(R.id.offline);
        findViewById(R.id.retry).setOnClickListener(v -> { if (web.getUrl() == null) web.loadUrl(origin + "/"); else web.reload(); });
        findViewById(R.id.tailscale).setOnClickListener(v -> tailscale());
        findViewById(R.id.change).setOnClickListener(v -> startActivity(new Intent(this, SetupActivity.class)));
        SoundService.onStop = () -> { if (web != null) web.evaluateJavascript("window.Speaker&&Speaker.stop()", null); };
        UploadService.onStop = () -> { if (web != null) web.evaluateJavascript("window.stopUpload&&stopUpload()", null); };
        updater = new Updater(this);
        openWeb(start(getIntent()));
    }

    @Override protected void onResume() { super.onResume(); if (updater != null) updater.look(); }

    private String start(Intent i) { String t = i.getStringExtra("tab"); return origin + ("screen".equals(t) || "deck".equals(t) ? "/#" + t : "/"); }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i); setIntent(i);
        if (web == null) return;
        String now = prefs(this).getString("address", origin);
        if (!now.equals(origin)) { recreate(); return; }
        String t = i.getStringExtra("tab");
        if (i.getBooleanExtra("fresh", false)) { web.loadUrl(start(i)); return; }
        if (!"screen".equals(t) && !"deck".equals(t)) return;
        web.evaluateJavascript("location.pathname==='/'&&typeof show==='function'?(show('" + t + "'),1):0", r -> { if (!"1".equals(r)) web.loadUrl(start(i)); });
    }

    private void openWeb(String url) {
        web = new MasterWebView(this); web.setBackgroundColor(Color.BLACK);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setTextZoom(100); s.setUseWideViewPort(true); s.setLoadWithOverviewMode(true);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebViewClient(new Client()); web.setWebChromeClient(new Chrome());
        web.setDownloadListener((u, agent, disposition, mime, size) -> download(u, agent, disposition, mime));
        // only pages from the PC's own address can talk to the app
        WebViewCompat.addWebMessageListener(web, "MasterApp", Set.of(origin), (v, m, from, main, reply) -> { if (main && m.getData() != null) message(m.getData(), reply); });
        WebViewCompat.addDocumentStartJavaScript(web, asset("bridge.js"), Set.of(origin));
        ((FrameLayout) findViewById(R.id.web)).addView(web, new FrameLayout.LayoutParams(-1, -1));
        if (url != null) web.loadUrl(url);
    }

    // ---- what a page can ask for
    private void message(String text, JavaScriptReplyProxy reply) {
        try {
            JSONObject m = new JSONObject(text); int n = m.optInt("n");
            Fingerprint.Done done = new Fingerprint.Done() {
                @Override public void ok(JSONObject a) { answer("ok", a); }
                @Override public void failed(String kind, String why) { try { JSONObject o = new JSONObject().put("n", n).put("kind", kind).put("message", why); reply.postMessage(o.toString()); } catch (JSONException e) { throw new IllegalStateException(e); } }
                private void answer(String k, JSONObject a) { try { reply.postMessage(new JSONObject().put("n", n).put(k, a).toString()); } catch (JSONException e) { throw new IllegalStateException(e); } }
            };
            switch (m.getString("op")) {
                case "get": finger.get(origin, m, done); break;
                case "create": finger.create(origin, m, done); break;
                case "awake": awake(m.optBoolean("on")); break;
                case "sound": sound(m.optBoolean("on")); break;
                case "upload": upload(m.optBoolean("on"), m.optString("title"), m.optInt("done")); break;
                case "pushState": done.ok(new JSONObject().put("on", Push.allowed(this))); break;
                case "push": push(m.getString("key"), done); break;
                default: break;
            }
        } catch (JSONException e) { /* not from our page: ignored */ }
    }

    private void awake(boolean on) { if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON); }

    private Runnable afterAsk;
    private void push(String key, Fingerprint.Done done) {
        Runnable go = () -> { if (Push.allowed(this)) Push.start(this, key, done); else done.failed("Error", getString(R.string.push_blocked)); };
        if (Push.allowed(this) || Build.VERSION.SDK_INT < 33) { go.run(); return; }
        afterAsk = go; requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTE);
    }

    private boolean playing;
    private void sound(boolean on) {
        if (on == playing) return;
        playing = on; web.playing(on); SoundService.set(this, on);
        if (on) askNote();
    }

    private void upload(boolean on, String title, int done) {
        if (web == null) return;
        web.sending(on); UploadService.show(this, on, title, done);
        if (on) askNote();
    }

    private void askNote() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED && !prefs(this).getBoolean("asked", false)) {
            prefs(this).edit().putBoolean("asked", true).apply(); requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 0);
        }
    }

    private final class Client extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if (same(u)) return false;
            if (!r.isForMainFrame()) return false;
            if ("intent".equals(u.getScheme()) || "tailscale".equals(u.getScheme())) tailscale();
            else if ("https".equals(u.getScheme()) || "http".equals(u.getScheme())) outside(u, null);
            return true;
        }
        @Override public void onPageStarted(WebView v, String u, android.graphics.Bitmap i) { failed = false; awake(false); upload(false, "", 0); }
        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) { failed = true; offline.setVisibility(View.VISIBLE); } }
        @Override public void onPageFinished(WebView v, String u) { if (!failed) offline.setVisibility(View.GONE); }
        @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {      // Android took the page's memory: open it again
            if (v != web) return true;
            boolean again = System.currentTimeMillis() - died < 60000; died = System.currentTimeMillis();
            sound(false); UploadService.show(MainActivity.this, false, "", 0); ((FrameLayout) findViewById(R.id.web)).removeView(web); web.destroy();
            if (again) { failed = true; openWeb(null); offline.setVisibility(View.VISIBLE); } else openWeb(origin + "/");      // twice in a minute: wait for "Try again"
            return true;
        }
    }

    private boolean same(Uri u) { return origin.equals(Address.clean(u.toString())) && "https".equals(u.getScheme()); }

    private final class Chrome extends WebChromeClient {
        @Override public void onPermissionRequest(PermissionRequest r) {
            runOnUiThread(() -> {
                if (!same(r.getOrigin())) { r.deny(); return; }
                List<String> need = new ArrayList<>();
                for (String p : r.getResources()) {
                    String a = PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(p) ? Manifest.permission.RECORD_AUDIO : PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(p) ? Manifest.permission.CAMERA : null;
                    if (a == null) { r.deny(); return; }
                    if (checkSelfPermission(a) != PackageManager.PERMISSION_GRANTED) need.add(a);
                }
                if (need.isEmpty()) { r.grant(r.getResources()); return; }
                if (asked != null) asked.deny();
                asked = r; requestPermissions(need.toArray(new String[0]), ASK);
            });
        }
        @Override public void onPermissionRequestCanceled(PermissionRequest r) { if (asked == r) asked = null; }
        @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
            if (picked != null) picked.onReceiveValue(null);
            picked = cb;
            Intent i = p.createIntent();
            if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            try { startActivityForResult(i, FILES); } catch (ActivityNotFoundException e) { picked = null; return false; }
            return true;
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] what, int[] given) {
        if (code == NOTE && afterAsk != null) { Runnable r = afterAsk; afterAsk = null; r.run(); return; }
        if (code != ASK || asked == null) return;
        PermissionRequest r = asked; asked = null; boolean ok = given.length > 0;
        for (int g : given) ok &= g == PackageManager.PERMISSION_GRANTED;
        if (ok) r.grant(r.getResources()); else r.deny();
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code != FILES || picked == null) return;
        Uri[] out = null;
        if (result == RESULT_OK && data != null) {
            if (data.getClipData() != null) { out = new Uri[data.getClipData().getItemCount()]; for (int i = 0; i < out.length; i++) out[i] = data.getClipData().getItemAt(i).getUri(); }
            else out = WebChromeClient.FileChooserParams.parseResult(result, data);
        }
        picked.onReceiveValue(out); picked = null;
    }

    private void download(String url, String agent, String disposition, String mime) {
        Uri u = Uri.parse(url);
        if (!same(u)) return;
        String path = u.getQueryParameter("path"), name = path != null ? path.substring(path.lastIndexOf('/') + 1) : null;      // as it is: a name can have # or % in it
        if (name == null || name.isEmpty()) name = URLUtil.guessFileName(url, disposition, mime);
        DownloadManager.Request r = new DownloadManager.Request(u).setMimeType(mime).addRequestHeader("User-Agent", agent).setTitle(name)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED).setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name.replaceAll("[\\\\/:*?\"<>|]", "_"));
        String cookie = CookieManager.getInstance().getCookie(url); if (cookie != null) r.addRequestHeader("Cookie", cookie);
        getSystemService(DownloadManager.class).enqueue(r); Toast.makeText(this, R.string.downloading, Toast.LENGTH_SHORT).show();
    }

    private void tailscale() {
        Intent i = getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
        if (i != null) startActivity(i); else outside(Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn"), null);
    }

    private void outside(Uri u, String app) {
        Intent i = new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try { startActivity(app == null ? i : new Intent(i).setPackage(app)); }
        catch (ActivityNotFoundException e) { try { startActivity(i); } catch (ActivityNotFoundException x) { /* no browser */ } }
    }

    private String asset(String n) {
        try (InputStream in = getAssets().open(n); ByteArrayOutputStream o = new ByteArrayOutputStream()) {
            byte[] b = new byte[8192]; int r; while ((r = in.read(b)) > 0) o.write(b, 0, r);
            return new String(o.toByteArray(), StandardCharsets.UTF_8);
        } catch (IOException e) { throw new IllegalStateException(e); }
    }

    private void fullScreen() {
        WindowInsetsController c = getWindow().getInsetsController(); if (c == null) return;
        c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE); c.hide(WindowInsets.Type.systemBars());
    }
    @Override public void onWindowFocusChanged(boolean f) { super.onWindowFocusChanged(f); if (f) fullScreen(); }

    @Override public void onBackPressed() {
        if (offline.getVisibility() != View.VISIBLE && web.canGoBack()) web.goBack(); else moveTaskToBack(true);
    }

    @Override protected void onDestroy() {
        SoundService.onStop = null; UploadService.onStop = null;
        if (updater != null) updater.close();
        if (web != null) { SoundService.set(this, false); UploadService.show(this, false, "", 0); web.destroy(); web = null; }
        super.onDestroy();
    }
}
