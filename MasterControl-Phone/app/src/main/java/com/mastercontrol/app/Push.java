package com.mastercontrol.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONException;
import org.json.JSONObject;
import org.unifiedpush.android.connector.FailedReason;
import org.unifiedpush.android.connector.PushService;
import org.unifiedpush.android.connector.UnifiedPush;
import org.unifiedpush.android.connector.data.PushEndpoint;
import org.unifiedpush.android.connector.data.PushMessage;

import java.nio.charset.StandardCharsets;

/** The PC's notifications, shown by this app with its own logo. They arrive encrypted through Play services, also when the app is closed. */
public final class Push extends PushService {
    private static final String ID = "pc", STATUS = "status", ALARM = "alarm";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static Fingerprint.Done waiting;      // the page that asked, main thread only

    static boolean allowed(Context c) { return c.getSystemService(NotificationManager.class).areNotificationsEnabled(); }

    /** Asks Play services for an address the PC can send to. The answer goes to the page, which tells the PC. */
    static void start(Context c, String key, Fingerprint.Done done) {
        if (waiting != null) waiting.failed("Error", c.getString(R.string.push_failed));
        waiting = done; Context app = c.getApplicationContext();
        MAIN.postDelayed(() -> { if (waiting == done) fail(app); }, 25000);
        try { UnifiedPush.saveDistributor(app, app.getPackageName()); UnifiedPush.register(app, ID, null, key); }
        catch (RuntimeException e) { fail(app); }
    }

    private static void fail(Context c) { Fingerprint.Done d = waiting; waiting = null; if (d != null) d.failed("Error", c.getString(R.string.push_failed)); }

    @Override public void onNewEndpoint(PushEndpoint e, String instance) {
        MAIN.post(() -> {
            Fingerprint.Done d = waiting; waiting = null;
            if (d == null || e.getPubKeySet() == null) { waiting = d; return; }      // a new address while nobody asks: the page finds it when it opens
            try { d.ok(new JSONObject().put("endpoint", e.getUrl()).put("keys", new JSONObject().put("p256dh", e.getPubKeySet().getPubKey()).put("auth", e.getPubKeySet().getAuth()))); }
            catch (JSONException x) { throw new IllegalStateException(x); }
        });
    }

    @Override public void onRegistrationFailed(FailedReason why, String instance) { MAIN.post(() -> fail(getApplicationContext())); }
    @Override public void onUnregistered(String instance) { }

    @Override public void onMessage(PushMessage m, String instance) {
        if (!m.getDecrypted()) return;      // not from our PC
        try { show(this, new JSONObject(new String(m.getContent(), StandardCharsets.UTF_8))); } catch (JSONException e) { /* not ours */ }
    }

    static void show(Context c, JSONObject o) {
        NotificationManager n = c.getSystemService(NotificationManager.class); boolean alarm = o.optBoolean("alarm");
        n.createNotificationChannel(new NotificationChannel(STATUS, c.getString(R.string.push_status), NotificationManager.IMPORTANCE_DEFAULT));
        NotificationChannel a = new NotificationChannel(ALARM, c.getString(R.string.push_alarm), NotificationManager.IMPORTANCE_HIGH);
        a.enableVibration(true); a.setVibrationPattern(new long[]{0, 400, 150, 400, 150, 800}); a.enableLights(true); a.setLightColor(0xFFFF0000); n.createNotificationChannel(a);
        PendingIntent open = PendingIntent.getActivity(c, 2, new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE);
        String body = o.optString("body");
        n.notify(o.optString("tag", "pc-status"), 2, new Notification.Builder(c, alarm ? ALARM : STATUS).setSmallIcon(R.drawable.ic_note).setColor(0xFF1F1F1F)
                .setContentTitle(o.optString("title", c.getString(R.string.app_name))).setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body))
                .setCategory(alarm ? Notification.CATEGORY_ALARM : Notification.CATEGORY_STATUS).setContentIntent(open).setAutoCancel(true).build());
    }
}
