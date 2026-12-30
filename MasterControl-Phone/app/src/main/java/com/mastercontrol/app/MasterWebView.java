package com.mastercontrol.app;

import android.content.Context;
import android.view.View;
import android.webkit.WebView;

/** Pages slow down when they think nobody looks. While the PC's sound plays here or files are sent, the page is told it is still on the screen. */
final class MasterWebView extends WebView {
    private boolean playing, sending; private int real = View.VISIBLE;

    MasterWebView(Context c) { super(c); }

    void playing(boolean on) { if (playing == on) return; playing = on; tell(); }

    void sending(boolean on) {
        if (sending == on) return;
        sending = on; tell(); setRendererPriorityPolicy(RENDERER_PRIORITY_IMPORTANT, !on);      // Android must not take the page's memory half way
    }

    private void tell() { super.onWindowVisibilityChanged(playing || sending ? View.VISIBLE : real); }

    @Override protected void onWindowVisibilityChanged(int v) { real = v; super.onWindowVisibilityChanged(playing || sending ? View.VISIBLE : v); }
}
