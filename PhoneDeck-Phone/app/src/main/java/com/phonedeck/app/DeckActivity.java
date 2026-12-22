package com.phonedeck.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.CancellationSignal;
import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

/** Full-screen view of the PC deck (served over USB). Closes itself if the PC never answers. */
public class DeckActivity extends Activity {
    WebView web;
    String url;
    int fails = 0;
    SharedPreferences sp;
    final Handler h = new Handler(Looper.getMainLooper());
    final Bridge bridge = new Bridge();
    PermissionRequest camReq;   // a page asked for the camera before the app had the Android permission

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        // draw edge to edge, including around the punch-hole camera
        if (android.os.Build.VERSION.SDK_INT >= 28)
            getWindow().getAttributes().layoutInDisplayCutoutMode =
                WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        sp = getSharedPreferences("pd", MODE_PRIVATE);
        readUrl(getIntent());
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setWebChromeClient(new WebChromeClient() {
            /** Camera preview on the Phone webcam page (the picture stays on the phone). Only the PC deck's own pages may ask, and only for video. */
            @Override public void onPermissionRequest(final PermissionRequest r) {
                runOnUiThread(() -> {
                    boolean mine = r.getOrigin() != null && String.valueOf(r.getOrigin().getHost()).equals(Uri.parse(url).getHost());
                    boolean video = r.getResources().length == 1 && PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(r.getResources()[0]);
                    if (!mine || !video) { r.deny(); return; }
                    if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) r.grant(r.getResources());
                    else {
                        if (camReq != null) camReq.deny();
                        camReq = r;
                        requestPermissions(new String[]{Manifest.permission.CAMERA}, 7);
                    }
                });
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest r) { if (camReq == r) camReq = null; }
        });
        web.addJavascriptInterface(bridge, "PhoneDeckNative");
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String u) {
                if (u != null && u.startsWith("http")) fails = 0;
            }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (!r.isForMainFrame()) return;
                if (++fails > 8) { leave(); return; }   // PC not there: go back to the launcher
                v.loadData("<body style='background:#000;color:#888;font-family:sans-serif;display:flex;"
                    + "align-items:center;justify-content:center;height:100vh;margin:0'>Waiting for PC…</body>",
                    "text/html", "utf-8");
                h.postDelayed(() -> web.loadUrl(url), 2500);
            }
        });
        web.loadUrl(url);
    }

    void readUrl(Intent i) {
        String u = i.getStringExtra("url");
        if (u != null) sp.edit().putString("url", u).apply();
        url = sp.getString("url", "http://localhost:38765");
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); readUrl(i); fails = 0; web.loadUrl(url); }

    @Override public void onRequestPermissionsResult(int code, String[] perms, int[] res) {
        super.onRequestPermissionsResult(code, perms, res);
        PermissionRequest r = camReq;
        camReq = null;
        if (code != 7 || r == null) return;
        if (res.length > 0 && res[0] == PackageManager.PERMISSION_GRANTED) r.grant(r.getResources()); else r.deny();
    }

    void leave() { finish(); overridePendingTransition(R.anim.fade_in, R.anim.zoom_out); }

    @Override public void onBackPressed() { leave(); }

    @Override protected void onDestroy() {
        bridge.audioStop();
        h.removeCallbacksAndMessages(null);
        if (web != null) web.destroy();
        super.onDestroy();
    }

    /** Lets the deck pages play the PC's audio on this phone's speaker (PCM streamed over USB). */
    class Bridge {
        volatile boolean on = false;
        volatile int gen = 0;
        volatile HttpURLConnection conn;

        @JavascriptInterface public boolean audioOn() { return on; }

        /** The PC's theme (bg,surface,text,muted,accent as #rrggbb) so the native launcher always matches. */
        @JavascriptInterface public void setPalette(String csv) { sp.edit().putString("pal", csv).apply(); }

        /** Fingerprint or face before a locked button runs. Needs Android 11+. */
        @JavascriptInterface public boolean authAvailable() {
            if (android.os.Build.VERSION.SDK_INT < 30) return false;
            try {
                BiometricManager m = getSystemService(BiometricManager.class);
                return m != null && m.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_WEAK) == BiometricManager.BIOMETRIC_SUCCESS;
            } catch (Exception e) { return false; }
        }

        /** Shows the system prompt; the answer goes back to the page as window.__pdAuth(id, true|false). */
        @JavascriptInterface public void authenticate(final String id, final String title) {
            final String rid = id.replaceAll("[^0-9]", "");
            runOnUiThread(() -> {
                try {
                    BiometricPrompt bp = new BiometricPrompt.Builder(DeckActivity.this)
                        .setTitle(title == null || title.isEmpty() ? "Confirm it's you" : title)
                        .setSubtitle("PhoneDeck")
                        .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_WEAK)
                        .setNegativeButton("Cancel", getMainExecutor(), (d, w) -> authReply(rid, false))
                        .build();
                    bp.authenticate(new CancellationSignal(), getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
                        @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) { authReply(rid, true); }
                        @Override public void onAuthenticationError(int code, CharSequence msg) { authReply(rid, false); }
                    });
                } catch (Exception e) { authReply(rid, false); }
            });
        }

        void authReply(String rid, boolean ok) {
            web.evaluateJavascript("window.__pdAuth&&window.__pdAuth('" + rid + "'," + ok + ")", null);
        }

        @JavascriptInterface public void setHaptics(boolean on) { sp.edit().putBoolean("haptics", on).apply(); }

        /** Short buzz for every button press on the deck pages. */
        @JavascriptInterface public void vibrate(int ms) {
            try {
                android.os.Vibrator v = (android.os.Vibrator) getSystemService(VIBRATOR_SERVICE);
                if (v == null || !v.hasVibrator()) return;
                int d = Math.max(5, Math.min(ms, 200));
                if (android.os.Build.VERSION.SDK_INT >= 26)
                    v.vibrate(android.os.VibrationEffect.createOneShot(d, android.os.VibrationEffect.DEFAULT_AMPLITUDE));
                else v.vibrate(d);
            } catch (Exception ignored) { }
        }

        @JavascriptInterface public synchronized void audioStart() {
            if (on) return;
            on = true;
            final int my = ++gen;
            new Thread(() -> pump(my), "pc-audio").start();
        }

        @JavascriptInterface public synchronized void audioStop() {
            on = false;
            gen++;
            HttpURLConnection c = conn;
            if (c != null) c.disconnect();
        }

        void pump(int my) {
            AudioTrack at = null;
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(new URL(url), "/api/audio/stream").openConnection();
                conn = c;
                c.setConnectTimeout(4000);
                DataInputStream in = new DataInputStream(new BufferedInputStream(c.getInputStream(), 1 << 16));
                int rate = in.readInt(), ch = in.readInt();
                int cfg = ch == 1 ? AudioFormat.CHANNEL_OUT_MONO : AudioFormat.CHANNEL_OUT_STEREO;
                int min = AudioTrack.getMinBufferSize(rate, cfg, AudioFormat.ENCODING_PCM_16BIT);
                int buf = Math.max(min, rate * ch * 2 / 8);   // about 125 ms
                at = new AudioTrack(AudioManager.STREAM_MUSIC, rate, cfg, AudioFormat.ENCODING_PCM_16BIT, buf, AudioTrack.MODE_STREAM);
                at.play();
                byte[] b = new byte[4096];
                int n;
                while (on && gen == my && (n = in.read(b)) > 0) at.write(b, 0, n);
            } catch (Exception e) {
                // connection closed or PC stopped streaming
            } finally {
                if (gen == my) on = false;
                if (at != null) { try { at.stop(); } catch (Exception ignored) { } at.release(); }
                if (c != null) c.disconnect();
            }
        }
    }

    @Override public void onWindowFocusChanged(boolean focus) {
        super.onWindowFocusChanged(focus);
        if (focus) getWindow().getDecorView().setSystemUiVisibility(
            View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
    }
}
