package com.mastercontrol.app;

import java.net.URI;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Turns what was typed, pasted or shared into the PC's plain address: https://name[:port], or null. */
final class Address {
    private Address() {}

    static String clean(String text) {
        if (text == null) return null;
        text = text.trim();
        Matcher m = Pattern.compile("https://[^\\s\"'<>]+", Pattern.CASE_INSENSITIVE).matcher(text);
        String found = m.find() ? m.group() : text.matches("[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+(:\\d+)?/?") ? "https://" + text : null;
        if (found == null) return null;
        try {
            URI u = new URI(found.split("[?#]")[0]);
            String host = u.getHost();
            if (host == null || u.getUserInfo() != null) return null;
            int port = u.getPort();
            return "https://" + host.toLowerCase(java.util.Locale.ROOT) + (port == -1 || port == 443 ? "" : ":" + port);
        } catch (Exception e) { return null; }
    }
}
