package com.mastercontrol.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Asks once for the PC's address. It is kept on this phone only. */
public final class SetupActivity extends Activity {
    private EditText address; private TextView problem; private Button go;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); setContentView(R.layout.setup);
        address = findViewById(R.id.address); problem = findViewById(R.id.problem); go = findViewById(R.id.go);
        String shared = Intent.ACTION_SEND.equals(getIntent().getAction()) ? Address.clean(getIntent().getStringExtra(Intent.EXTRA_TEXT)) : null;
        if (b == null) address.setText(shared != null ? shared : MainActivity.prefs(this).getString("address", ""));
        go.setOnClickListener(v -> check());
        address.setOnEditorActionListener((v, a, e) -> { if (a == EditorInfo.IME_ACTION_GO) { check(); return true; } return false; });
    }

    private void check() {
        String a = Address.clean(address.getText().toString());
        if (a == null) { problem.setText(R.string.setup_bad); return; }
        address.setText(a); problem.setText(""); go.setEnabled(false); go.setText(R.string.setup_checking);
        new Thread(() -> {
            int why = 0;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(a + "/api/ping").openConnection();
                c.setConnectTimeout(8000); c.setReadTimeout(8000); c.setInstanceFollowRedirects(false);
                try (InputStream in = c.getInputStream()) {
                    byte[] buf = new byte[65536]; int n = 0, r; while (n < buf.length && (r = in.read(buf, n, buf.length - n)) > 0) n += r;
                    if (!new JSONObject(new String(buf, 0, n, "UTF-8")).has("enrolled")) why = R.string.setup_other;
                } finally { c.disconnect(); }
            } catch (org.json.JSONException e) { why = R.string.setup_other; } catch (Exception e) { why = R.string.setup_unreachable; }
            int w = why; runOnUiThread(() -> done(a, w));
        }).start();
    }

    private void done(String a, int why) {
        if (isDestroyed()) return;
        go.setEnabled(true); go.setText(R.string.setup_go);
        if (why != 0) { problem.setText(why); problem.setVisibility(View.VISIBLE); return; }
        MainActivity.prefs(this).edit().putString("address", a).apply();
        startActivity(new Intent(this, MainActivity.class).putExtra("fresh", true).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP)); finish();
    }
}
