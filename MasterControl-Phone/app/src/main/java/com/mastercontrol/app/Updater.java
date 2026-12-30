package com.mastercontrol.app;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import android.view.View;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

/** Looks in the updates repository (R.string.updates) for a newer version of this app and installs it after a tap. Android itself refuses one that isn't signed with the same key. */
final class Updater {
    private static final int MAX = 64 << 20;
    private static Updater shown;
    private final Activity a; private final String from; private final View bar; private final TextView text; private final View go, later;
    private String sha, file; private boolean busy, allowing; private long looked;

    Updater(Activity a) {
        this.a = a; from = a.getString(R.string.updates); shown = this;
        bar = a.findViewById(R.id.update); text = a.findViewById(R.id.update_text); go = a.findViewById(R.id.update_go); later = a.findViewById(R.id.update_later);
        go.setOnClickListener(v -> install());
        later.setOnClickListener(v -> bar.setVisibility(View.GONE));
    }

    void close() { if (shown == this) shown = null; }

    /** At most once an hour, when the app comes to the front. */
    void look() {
        if (allowing) { allowing = false; if (a.getPackageManager().canRequestPackageInstalls()) install(); return; }
        if (busy || System.currentTimeMillis() - looked < 3600_000) return;
        looked = System.currentTimeMillis();
        new Thread(() -> {
            try {
                JSONObject v = new JSONObject(new String(get("version.json", 65536), "UTF-8"));
                String s = v.getString("sha256"), f = v.getString("file");
                if (!newer(v.getLong("code"), a.getPackageManager().getPackageInfo(a.getPackageName(), 0).getLongVersionCode()) || !s.matches("[0-9a-f]{64}") || !f.matches("[A-Za-z0-9._-]+\\.apk")) return;
                a.runOnUiThread(() -> { sha = s; file = f; say(R.string.update_ready, true); });
            } catch (Exception e) { looked = 0; /* offline, or nothing there: look again next time */ }
        }).start();
    }

    static boolean newer(long there, long here) { return there > here; }

    private void say(int what, boolean ask) {
        if (a.isDestroyed()) return;
        text.setText(what); go.setVisibility(ask ? View.VISIBLE : View.GONE); later.setVisibility(ask ? View.VISIBLE : View.GONE); bar.setVisibility(View.VISIBLE);
    }

    private void install() {
        if (busy || sha == null) return;
        if (!a.getPackageManager().canRequestPackageInstalls()) {
            allowing = true; say(R.string.update_allow, true);
            a.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + a.getPackageName()))); return;
        }
        busy = true; say(R.string.update_getting, false);
        new Thread(() -> {
            try {
                byte[] apk = get(file, MAX);
                if (!sha.equals(hash(apk))) throw new IOException("not the file that was announced");
                a.runOnUiThread(() -> say(R.string.update_installing, false));
                PackageInstaller in = a.getPackageManager().getPackageInstaller();
                PackageInstaller.SessionParams p = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                p.setAppPackageName(a.getPackageName()); p.setSize(apk.length);
                if (Build.VERSION.SDK_INT >= 31) p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                int id = in.createSession(p);
                try (PackageInstaller.Session s = in.openSession(id)) {
                    try (OutputStream o = s.openWrite("app", 0, apk.length)) { o.write(apk); s.fsync(o); }
                    int f = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    s.commit(PendingIntent.getBroadcast(a, id, new Intent(a, Result.class), f).getIntentSender());
                }
            } catch (Exception e) { a.runOnUiThread(() -> { busy = false; say(R.string.update_failed, true); }); }
        }).start();
    }

    static String hash(byte[] b) throws Exception {
        StringBuilder s = new StringBuilder();
        for (byte x : MessageDigest.getInstance("SHA-256").digest(b)) s.append(String.format("%02x", x));
        return s.toString();
    }

    private byte[] get(String path, int max) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(from + path).openConnection();
        c.setConnectTimeout(8000); c.setReadTimeout(20000); c.setInstanceFollowRedirects(false); c.setUseCaches(false);
        try {
            if (c.getResponseCode() != 200) throw new IOException("no such file");
            try (InputStream in = c.getInputStream(); ByteArrayOutputStream o = new ByteArrayOutputStream()) {
                byte[] b = new byte[65536]; int r;
                while ((r = in.read(b)) > 0) { o.write(b, 0, r); if (o.size() > max) throw new IOException("too large"); }
                return o.toByteArray();
            }
        } finally { c.disconnect(); }
    }

    /** What Android says about the installation. */
    public static final class Result extends BroadcastReceiver {
        @Override public void onReceive(Context c, Intent i) {
            int st = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE); Updater u = shown;
            if (st == PackageInstaller.STATUS_PENDING_USER_ACTION) {      // Android wants its own confirmation first
                Intent ask = Build.VERSION.SDK_INT >= 33 ? i.getParcelableExtra(Intent.EXTRA_INTENT, Intent.class) : (Intent) i.getParcelableExtra(Intent.EXTRA_INTENT);
                if (ask != null && u != null) u.a.startActivity(ask);
                return;
            }
            if (u == null || st == PackageInstaller.STATUS_SUCCESS) return;
            u.busy = false;
            if (st == PackageInstaller.STATUS_FAILURE_ABORTED) u.say(R.string.update_ready, true);
            else u.say(st == PackageInstaller.STATUS_FAILURE_CONFLICT || st == PackageInstaller.STATUS_FAILURE_INCOMPATIBLE ? R.string.update_key : R.string.update_failed, true);
        }
    }
}
