package com.phonedeck.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.GridView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextClock;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** PhoneDeck launcher: home screen, dock, app drawer with search, themes, and a button to the PC deck. */
public class LauncherActivity extends Activity {
    static final int WRAP = ViewGroup.LayoutParams.WRAP_CONTENT, MATCH = ViewGroup.LayoutParams.MATCH_PARENT;
    static final int DLG = android.R.style.Theme_DeviceDefault_Dialog_Alert;
    static final String[] NAMES = {"Midnight", "AMOLED", "Sunset", "Ocean", "Forest", "Mocha", "Lavender", "Synthwave", "Paper"};
    // bg, surface, text, muted, accent  (add a palette: add a name above and a row here)
    static final int[][] PAL = {
        {0xFF0B0F19, 0xFF161C2B, 0xFFE5E7EB, 0xFF9CA3AF, 0xFF818CF8},
        {0xFF000000, 0xFF0E0E0E, 0xFFFFFFFF, 0xFF8B8B8B, 0xFF22D3EE},
        {0xFF1A0F1F, 0xFF2A1730, 0xFFFDE8E0, 0xFFC4A3B0, 0xFFFB7185},
        {0xFF07161F, 0xFF0D2530, 0xFFE0F2FE, 0xFF8FB4C4, 0xFF38BDF8},
        {0xFF0A1510, 0xFF12241B, 0xFFE6F4EA, 0xFF8FB09C, 0xFF4ADE80},
        {0xFF1C1512, 0xFF2A201B, 0xFFF3E9E2, 0xFFB5A398, 0xFFE0A96D},
        {0xFF15121F, 0xFF211C33, 0xFFECE8FF, 0xFFA69FC9, 0xFFC084FC},
        {0xFF120A24, 0xFF1D1038, 0xFFF5E9FF, 0xFFB79BD9, 0xFFFF4FD8},
        {0xFFF6F4EF, 0xFFFFFFFF, 0xFF1F2430, 0xFF6B7280, 0xFF2563EB}};

    static class App { String label, pkg; Drawable icon; }

    SharedPreferences sp;
    int[] P;
    FrameLayout root;
    LinearLayout dock, drawer;
    GridView grid;
    EditText search;
    final List<App> all = new ArrayList<>(), shown = new ArrayList<>();
    BaseAdapter ad;
    BroadcastReceiver rec;
    GestureDetector gd;
    String applied;

    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    int alpha(int c, int a) { return (c & 0x00FFFFFF) | (a << 24); }
    int ink(int c) { return (0.299 * Color.red(c) + 0.587 * Color.green(c) + 0.114 * Color.blue(c)) > 150 ? 0xFF111111 : Color.WHITE; }
    GradientDrawable rr(int c, int r) { GradientDrawable g = new GradientDrawable(); g.setColor(c); g.setCornerRadius(dp(r)); return g; }
    LinearLayout.LayoutParams lpm(int left) { LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(WRAP, WRAP); l.leftMargin = dp(left); return l; }

    void tick(View v) { if (sp.getBoolean("haptics", true)) v.performHapticFeedback(android.view.HapticFeedbackConstants.KEYBOARD_TAP); }

    TextView pill(String t, int bg, int fg) {
        TextView v = new TextView(this);
        v.setText(t); v.setTextColor(fg); v.setTextSize(15);
        v.setPadding(dp(18), dp(10), dp(18), dp(10)); v.setBackground(rr(bg, 22));
        return v;
    }

    void style(TextView t, int size) {
        t.setTextSize(size); t.setTextColor(Color.WHITE); t.setGravity(Gravity.CENTER);
        t.setShadowLayer(8, 0, 2, 0x99000000);
    }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        sp = getSharedPreferences("pd", MODE_PRIVATE);
        P = loadPal();
        applied = palKey();
        root = new FrameLayout(this);
        setContentView(root);

        // ---- home screen ----
        LinearLayout home = new LinearLayout(this);
        home.setOrientation(LinearLayout.VERTICAL);
        home.setGravity(Gravity.CENTER_HORIZONTAL);
        home.setPadding(dp(16), dp(72), dp(16), dp(20));
        TextClock clock = new TextClock(this);
        clock.setFormat24Hour("HH:mm"); clock.setFormat12Hour("h:mm");
        style(clock, 76);
        clock.setTypeface(Typeface.create("sans-serif-thin", Typeface.NORMAL));
        TextClock date = new TextClock(this);
        date.setFormat24Hour("EEEE, d MMMM"); date.setFormat12Hour("EEEE, d MMMM");
        style(date, 18);
        home.addView(clock);
        home.addView(date);
        home.addView(new View(this), new LinearLayout.LayoutParams(1, 0, 1f));

        TextView deck = pill("📟  PC Deck", P[4], ink(P[4]));
        deck.setOnClickListener(v -> { tick(v); startActivity(new Intent(this, DeckActivity.class)); overridePendingTransition(R.anim.zoom_in, R.anim.fade_out); });
        TextView apps = pill("⌃  Apps", alpha(P[1], 0xDD), P[2]);
        apps.setOnClickListener(v -> { tick(v); openDrawer(); });
        TextView cog = pill("⚙", alpha(P[1], 0xDD), P[2]);
        cog.setOnClickListener(v -> { tick(v); settings(); });
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER);
        row.addView(deck);
        row.addView(apps, lpm(10));
        row.addView(cog, lpm(10));
        LinearLayout.LayoutParams rl = new LinearLayout.LayoutParams(WRAP, WRAP);
        rl.bottomMargin = dp(16);
        home.addView(row, rl);

        dock = new LinearLayout(this);
        dock.setGravity(Gravity.CENTER);
        dock.setMinimumHeight(dp(70));
        dock.setBackground(rr(alpha(P[1], 0xDD), 28));
        home.addView(dock, new LinearLayout.LayoutParams(MATCH, WRAP));
        root.addView(home, new FrameLayout.LayoutParams(MATCH, MATCH));

        gd = new GestureDetector(this, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent e) { return true; }
            @Override public boolean onFling(MotionEvent e1, MotionEvent e2, float vx, float vy) {
                if (vy < -900 && Math.abs(vy) > Math.abs(vx)) { openDrawer(); return true; }
                return false;
            }
            @Override public void onLongPress(MotionEvent e) { settings(); }
        });
        home.setOnTouchListener((v, e) -> gd.onTouchEvent(e));

        // ---- app drawer ----
        drawer = new LinearLayout(this);
        drawer.setOrientation(LinearLayout.VERTICAL);
        drawer.setBackgroundColor(alpha(P[0], 0xF2));
        drawer.setPadding(dp(14), dp(48), dp(14), 0);
        drawer.setVisibility(View.GONE);
        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        search = new EditText(this);
        search.setHint("Search apps"); search.setSingleLine(true);
        search.setTextColor(P[2]); search.setHintTextColor(P[3]);
        search.setBackground(rr(P[1], 20));
        search.setPadding(dp(16), dp(10), dp(16), dp(10));
        search.setImeOptions(EditorInfo.IME_ACTION_GO);
        bar.addView(search, new LinearLayout.LayoutParams(0, WRAP, 1f));
        TextView close = pill("✕", P[1], P[2]);
        close.setOnClickListener(v -> { tick(v); closeDrawer(true); });
        bar.addView(close, lpm(8));
        drawer.addView(bar, new LinearLayout.LayoutParams(MATCH, WRAP));

        grid = new GridView(this);
        grid.setNumColumns(GridView.AUTO_FIT);
        grid.setColumnWidth(dp(84));
        grid.setVerticalSpacing(dp(14));
        grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
        grid.setSelector(new ColorDrawable(0));
        grid.setPadding(0, dp(14), 0, dp(14));
        grid.setClipToPadding(false);
        ad = new BaseAdapter() {
            @Override public int getCount() { return shown.size(); }
            @Override public Object getItem(int i) { return shown.get(i); }
            @Override public long getItemId(int i) { return i; }
            @Override public View getView(int i, View c, ViewGroup parent) {
                if (c == null) {
                    LinearLayout l = new LinearLayout(LauncherActivity.this);
                    l.setOrientation(LinearLayout.VERTICAL);
                    l.setGravity(Gravity.CENTER_HORIZONTAL);
                    l.addView(new ImageView(LauncherActivity.this), new LinearLayout.LayoutParams(dp(52), dp(52)));
                    TextView t = new TextView(LauncherActivity.this);
                    t.setTextColor(P[2]); t.setTextSize(12); t.setSingleLine(true);
                    t.setEllipsize(TextUtils.TruncateAt.END); t.setGravity(Gravity.CENTER);
                    l.addView(t, new LinearLayout.LayoutParams(MATCH, WRAP));
                    c = l;
                }
                LinearLayout l = (LinearLayout) c;
                ((ImageView) l.getChildAt(0)).setImageDrawable(shown.get(i).icon);
                ((TextView) l.getChildAt(1)).setText(shown.get(i).label);
                return c;
            }
        };
        grid.setAdapter(ad);
        grid.setOnItemClickListener((p, v, pos, id) -> { tick(v); launch(shown.get(pos)); });
        grid.setOnItemLongClickListener((p, v, pos, id) -> { appMenu(shown.get(pos)); return true; });
        drawer.addView(grid, new LinearLayout.LayoutParams(MATCH, 0, 1f));
        root.addView(drawer, new FrameLayout.LayoutParams(MATCH, MATCH));

        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int st, int c, int af) { }
            @Override public void onTextChanged(CharSequence s, int st, int bf, int c) { filter(s.toString()); }
            @Override public void afterTextChanged(Editable e) { }
        });
        search.setOnEditorActionListener((v, id, e) -> { if (!shown.isEmpty()) launch(shown.get(0)); return true; });

        rec = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { loadApps(); } };
        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_PACKAGE_ADDED);
        f.addAction(Intent.ACTION_PACKAGE_REMOVED);
        f.addDataScheme("package");
        registerReceiver(rec, f);
        loadApps();
    }

    /** Colors come from the PC's theme when connected (prefs "pal"), otherwise from the built-in palettes. */
    int[] loadPal() {
        String s = sp.getString("pal", null);
        if (s != null) {
            try {
                String[] a = s.split(",");
                if (a.length == 5) { int[] r = new int[5]; for (int i = 0; i < 5; i++) r[i] = Color.parseColor(a[i].trim()); return r; }
            } catch (Exception ignored) { }
        }
        return PAL[Math.min(sp.getInt("theme", 0), PAL.length - 1)];
    }

    String palKey() { return sp.getString("pal", "") + "|" + sp.getInt("theme", 0); }

    @Override protected void onResume() {
        super.onResume();
        if (applied != null && !palKey().equals(applied)) recreate();   // theme changed on the PC/phone deck
    }

    @Override protected void onDestroy() { unregisterReceiver(rec); super.onDestroy(); }
    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); closeDrawer(false); }
    @Override public void onBackPressed() { closeDrawer(true); }   // a launcher never exits

    // ---- apps ----
    void loadApps() {
        PackageManager pm = getPackageManager();
        Intent q = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        all.clear();
        for (ResolveInfo r : pm.queryIntentActivities(q, 0)) {
            if (r.activityInfo.packageName.equals(getPackageName())) continue;
            App a = new App();
            a.label = r.loadLabel(pm).toString();
            a.pkg = r.activityInfo.packageName;
            a.icon = r.loadIcon(pm);
            all.add(a);
        }
        Collections.sort(all, (x, y) -> x.label.compareToIgnoreCase(y.label));
        filter(search.getText().toString());
        buildDock();
    }

    Set<String> hidden() { return new HashSet<>(sp.getStringSet("hidden", new HashSet<String>())); }

    void filter(String text) {
        String q = text.toLowerCase().trim();
        Set<String> h = hidden();
        shown.clear();
        for (App a : all) {
            if (q.isEmpty() ? h.contains(a.pkg) : !a.label.toLowerCase().contains(q)) continue;
            shown.add(a);
        }
        ad.notifyDataSetChanged();
    }

    App find(String pkg) { for (App a : all) if (a.pkg.equals(pkg)) return a; return null; }

    void launch(App a) {
        Intent i = getPackageManager().getLaunchIntentForPackage(a.pkg);
        if (i != null) startActivity(i);
        closeDrawer(false);
    }

    // ---- dock ----
    String defPkg(Intent i) {
        ResolveInfo r = getPackageManager().resolveActivity(i, PackageManager.MATCH_DEFAULT_ONLY);
        if (r == null || r.activityInfo == null) return null;
        String p = r.activityInfo.packageName;
        return p.equals("android") ? null : p;
    }

    List<String> dockList() {
        List<String> l = new ArrayList<>();
        String s = sp.getString("dock", null);
        if (s != null) { if (!s.isEmpty()) l.addAll(Arrays.asList(s.split(","))); return l; }
        Intent[] d = {new Intent(Intent.ACTION_DIAL), new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:")),
            new Intent(Intent.ACTION_VIEW, Uri.parse("https://example.com")), new Intent(MediaStore.ACTION_IMAGE_CAPTURE)};
        for (Intent i : d) { String p = defPkg(i); if (p != null && !l.contains(p)) l.add(p); }
        return l;
    }

    void saveDock(List<String> l) { sp.edit().putString("dock", TextUtils.join(",", l)).apply(); }

    void buildDock() {
        dock.removeAllViews();
        for (String p : dockList()) {
            final App ap = find(p);
            if (ap == null) continue;
            ImageView v = new ImageView(this);
            v.setImageDrawable(ap.icon);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(54), 1f);
            lp.setMargins(dp(4), dp(8), dp(4), dp(8));
            dock.addView(v, lp);
            v.setOnClickListener(x -> { tick(x); launch(ap); });
            v.setOnLongClickListener(x -> {
                new AlertDialog.Builder(this, DLG).setTitle(ap.label).setItems(new String[]{"Remove from dock"}, (d, w) -> {
                    List<String> l = dockList(); l.remove(ap.pkg); saveDock(l); buildDock();
                }).show();
                return true;
            });
        }
    }

    // ---- menus ----
    void appMenu(final App ap) {
        final boolean hid = hidden().contains(ap.pkg);
        String[] o = {"Add to dock", hid ? "Unhide" : "Hide", "App info", "Uninstall"};
        new AlertDialog.Builder(this, DLG).setTitle(ap.label).setItems(o, (d, w) -> {
            if (w == 0) {
                List<String> l = dockList();
                if (!l.contains(ap.pkg)) { if (l.size() >= 5) l.remove(4); l.add(ap.pkg); saveDock(l); buildDock(); }
            } else if (w == 1) {
                Set<String> h = hidden();
                if (hid) h.remove(ap.pkg); else h.add(ap.pkg);
                sp.edit().putStringSet("hidden", h).apply();
                filter(search.getText().toString());
            } else if (w == 2) {
                startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + ap.pkg)));
            } else {
                startActivity(new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + ap.pkg)));
            }
        }).show();
    }

    void settings() {
        String[] o = {"Theme", "Wallpaper", "Unhide all apps", "Android settings"};
        new AlertDialog.Builder(this, DLG).setTitle("PhoneDeck").setItems(o, (d, w) -> {
            if (w == 0) {
                new AlertDialog.Builder(this, DLG).setTitle("Theme").setSingleChoiceItems(NAMES, sp.getInt("theme", 0), (d2, k) -> {
                    sp.edit().putInt("theme", k).remove("pal").apply(); d2.dismiss(); recreate();
                }).show();
            } else if (w == 1) {
                startActivity(Intent.createChooser(new Intent(Intent.ACTION_SET_WALLPAPER), "Wallpaper"));
            } else if (w == 2) {
                sp.edit().remove("hidden").apply(); filter(search.getText().toString());
            } else {
                startActivity(new Intent(Settings.ACTION_SETTINGS));
            }
        }).show();
    }

    // ---- drawer open/close ----
    void openDrawer() {
        grid.setSelection(0);
        drawer.setAlpha(0f);
        drawer.setTranslationY(dp(70));
        drawer.setVisibility(View.VISIBLE);
        drawer.animate().alpha(1f).translationY(0).setDuration(260);
    }

    void closeDrawer(boolean anim) {
        if (drawer.getVisibility() != View.VISIBLE) return;
        search.setText("");
        InputMethodManager m = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        m.hideSoftInputFromWindow(search.getWindowToken(), 0);
        if (anim) drawer.animate().alpha(0f).translationY(dp(70)).setDuration(200).withEndAction(() -> drawer.setVisibility(View.GONE));
        else { drawer.animate().cancel(); drawer.setVisibility(View.GONE); }
    }
}
