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

/** Keeps the app running while the PC's sound plays on this phone, also with the screen off. The sound itself is made by the page. */
public final class SoundService extends Service {
    private static final String STOP = "stop", CHANNEL = "sound";
    static Runnable onStop;      // set by the open app: turns the speaker off in the page
    private PowerManager.WakeLock cpu; private WifiManager.WifiLock wifi;

    static void set(Context c, boolean on) {
        Intent i = new Intent(c, SoundService.class);
        if (on) try { c.startForegroundService(i); } catch (IllegalStateException e) { /* not allowed from the background: the sound goes on while the app is open */ }
        else c.stopService(i);
    }

    @Override public int onStartCommand(Intent in, int flags, int id) {
        NotificationManager m = getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel(CHANNEL, getString(R.string.sound_channel), NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE),
                stop = PendingIntent.getService(this, 1, new Intent(this, SoundService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        startForeground(1, new Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_note).setContentTitle(getString(R.string.sound_title))
                .setContentIntent(open).setOngoing(true)
                .addAction(new Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_note), getString(R.string.sound_stop), stop).build())
                .build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
        if (in == null || STOP.equals(in.getAction())) { if (onStop != null) onStop.run(); stopSelf(); return START_NOT_STICKY; }
        if (cpu == null) {
            cpu = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "MasterControl:sound"); cpu.acquire();
            wifi = getApplicationContext().getSystemService(WifiManager.class).createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "MasterControl:sound"); wifi.acquire();
        }
        return START_NOT_STICKY;
    }

    @Override public void onTaskRemoved(Intent i) { stopSelf(); }      // swiped away: the page is gone, so is the sound
    @Override public void onDestroy() { if (cpu != null) cpu.release(); if (wifi != null) wifi.release(); cpu = null; wifi = null; }
    @Override public IBinder onBind(Intent i) { return null; }
}
