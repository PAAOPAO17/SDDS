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
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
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
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/** Full-screen view of the PC deck (served over USB). While the PC is away it says so and keeps trying; it never closes itself or stays black. */
public class DeckActivity extends Activity {
    WebView web;
    String url;
    int fails = 0;
    boolean bad, shown = true;   // the last try failed; the waiting screen is up
    LinearLayout wait;
    TextView big, small;
    final Runnable retry = this::go, late = () -> { web.stopLoading(); failed(); };   // late: the PC accepted the call but sent nothing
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
        FrameLayout root = new FrameLayout(this);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(waitScreen(), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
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
            @Override public void onPageStarted(WebView v, String u, android.graphics.Bitmap f) { if (!bad) arm(); }
            @Override public void onPageCommitVisible(WebView v, String u) { if (!bad) ready(); }
            @Override public void onPageFinished(WebView v, String u) { if (!bad) ready(); }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) failed();
            }
            /** Android took the page's memory back: open a fresh one instead of showing nothing. */
            @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
                h.removeCallbacksAndMessages(null);
                ((ViewGroup) v.getParent()).removeView(v);
                v.destroy();
                web = null;
                recreate();
                return true;
            }
        });
        go();
    }

    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    TextView text(int size, int color) {
        TextView v = new TextView(this);
        v.setTextSize(size); v.setTextColor(color); v.setGravity(Gravity.CENTER);
        return v;
    }

    TextView button(String t, boolean main, Runnable r) {
        TextView v = text(15, main ? 0xFF0A0A0B : 0xFFF7F7F8);
        v.setText(t); v.setMinHeight(dp(48)); v.setPadding(dp(22), 0, dp(22), 0);
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setColor(main ? 0xFFF7F7F8 : 0xFF1B1B1D); g.setCornerRadius(dp(12));
        v.setBackground(g);
        v.setOnClickListener(x -> r.run());
        return v;
    }

    /** What you see instead of a black screen while the PC is not there. */
    View waitScreen() {
        wait = new LinearLayout(this);
        wait.setOrientation(LinearLayout.VERTICAL);
        wait.setGravity(Gravity.CENTER);
        wait.setBackgroundColor(0xFF0A0A0B);
        wait.setClickable(true);
        wait.setPadding(dp(28), dp(28), dp(28), dp(28));
        big = text(24, 0xFFF7F7F8);
        small = text(15, 0xFF9D9DA3);
        small.setPadding(0, dp(8), 0, dp(24));
        LinearLayout row = new LinearLayout(this);
        row.addView(button("Try now", true, () -> { fails = 0; say(); go(); }));
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        l.leftMargin = dp(12);
        row.addView(button("Phone home", false, this::leave), l);
        row.setGravity(Gravity.CENTER);
        wait.addView(big); wait.addView(small); wait.addView(row);
        say();
        return wait;
    }

    void say() {
        boolean lost = fails > 3;
        big.setText(lost ? "Can't reach the PC" : "Connecting to the PC");
        small.setText(lost ? "Check the cable, and that DECK is open on the PC.\nThe deck comes back by itself." : "This takes a few seconds");
    }

    /** Opens the deck. If nothing arrives in 12 seconds it counts as failed. */
    void go() {
        h.removeCallbacks(retry);
        bad = false;
        arm();
        web.loadUrl(url);
    }

    void arm() { h.removeCallbacks(late); h.postDelayed(late, 12000); }

    void ready() {
        h.removeCallbacks(late);
        h.removeCallbacks(retry);
        fails = 0;
        if (!shown) return;
        shown = false;
        wait.setVisibility(View.GONE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    void failed() {
        if (bad) return;
        bad = true;
        fails++;
        h.removeCallbacks(late);
        say();
        shown = true;
        wait.setVisibility(View.VISIBLE);
        if (fails > 40) getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);   // about 3 minutes: let the phone sleep, it still keeps trying
        h.postDelayed(retry, fails < 10 ? 2000 : 5000);
    }

    void readUrl(Intent i) {
        String u = i.getStringExtra("url");
        if (u != null) sp.edit().putString("url", u).apply();
        url = sp.getString("url", "http://localhost:38765");
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); readUrl(i); fails = 0; say(); go(); }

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
