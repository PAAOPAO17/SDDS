package com.mastercontrol.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.drawable.Icon;
import android.net.wifi.WifiManager;
import android.os.IBinder;
import android.os.PowerManager;

/** Keeps the app running while files go to the phone on USB, also in the background or with the screen off. The page sends the files; this shows how far they are. */
public final class UploadService extends Service {
    private static final String STOP = "stop", CHANNEL = "upload";
    private static final int ID = 2;
    static Runnable onStop;      // set by the open app: stops the upload in the page
    private static boolean on; private static UploadService self; private static String title = ""; private static int done;
    private PowerManager.WakeLock cpu; private WifiManager.WifiLock wifi;

    /** done: 0 to 100 */
    static void show(Context c, boolean up, String text, int percent) {
        title = text; done = Math.max(0, Math.min(100, percent));
        if (!up) { on = false; if (self != null) self.stopSelf(); return; }      // one that is only just starting sees it by itself
        if (on) { c.getSystemService(NotificationManager.class).notify(ID, note(c)); return; }
        try { c.startForegroundService(new Intent(c, UploadService.class)); on = true; } catch (IllegalStateException e) { /* not allowed from the background: it goes on while the app is open */ }
    }

    private static Notification note(Context c) {
        c.getSystemService(NotificationManager.class).createNotificationChannel(new NotificationChannel(CHANNEL, c.getString(R.string.upload_channel), NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class), PendingIntent.FLAG_IMMUTABLE),
                stop = PendingIntent.getService(c, 2, new Intent(c, UploadService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(c, CHANNEL).setSmallIcon(R.drawable.ic_note).setContentTitle(title.isEmpty() ? c.getString(R.string.upload_title) : title)
                .setContentText(c.getString(R.string.upload_title) + ", " + done + "%").setProgress(100, done, false).setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true)
                .addAction(new Notification.Action.Builder(Icon.createWithResource(c, R.drawable.ic_note), c.getString(R.string.sound_stop), stop).build()).build();
    }

    @Override public int onStartCommand(Intent in, int flags, int id) {
        self = this;
        startForeground(ID, note(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        if (in == null || STOP.equals(in.getAction()) || !on) { if (in != null && STOP.equals(in.getAction()) && onStop != null) onStop.run(); on = false; stopSelf(); return START_NOT_STICKY; }
        if (cpu == null) {
            cpu = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "MasterControl:upload"); cpu.acquire(6 * 3600_000L);
            wifi = getApplicationContext().getSystemService(WifiManager.class).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "MasterControl:upload"); wifi.acquire();
        }
        return START_NOT_STICKY;
    }

    @Override public void onTaskRemoved(Intent i) { stopSelf(); }      // swiped away: the page is gone. Chosen again later, the file goes on where it stopped
    @Override public void onDestroy() { on = false; self = null; if (cpu != null && cpu.isHeld()) cpu.release(); if (wifi != null) wifi.release(); cpu = null; wifi = null; }
    @Override public IBinder onBind(Intent i) { return null; }
}
