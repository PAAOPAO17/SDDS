package com.mastercontrol.app;

import android.content.Context;
import android.view.View;
import android.webkit.WebView;

/** Pages slow down when they think nobody looks. While the PC's sound plays here, the page is told it is still on the screen. */
final class MasterWebView extends WebView {
    private boolean playing; private int real = View.VISIBLE;

    MasterWebView(Context c) { super(c); }

    void playing(boolean on) { if (playing == on) return; playing = on; super.onWindowVisibilityChanged(on ? View.VISIBLE : real); }

    @Override protected void onWindowVisibilityChanged(int v) { real = v; super.onWindowVisibilityChanged(playing ? View.VISIBLE : v); }
}
