package com.mastercontrol.app;

import java.io.ByteArrayOutputStream;
import java.math.BigInteger;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.interfaces.ECPublicKey;
import java.util.Base64;

/**
 * The messages a fingerprint sign-in (WebAuthn) sends to the PC, made by the app itself. A WebView can't do this for an address that only exists
 * inside Tailscale: Google has to look the address up from outside first. The PC checks them exactly like the ones from Chrome.
 * Nothing Android in here, so it can be tested on a computer.
 */
final class Passkey {
    private Passkey() {}

    static final int USER_PRESENT = 0x01, USER_VERIFIED = 0x04, HAS_KEY = 0x40;

    static String b64(byte[] b) { return Base64.getUrlEncoder().withoutPadding().encodeToString(b); }
    static byte[] unb64(String s) { return Base64.getUrlDecoder().decode(s); }

    static byte[] sha256(byte[] b) {
        try { return MessageDigest.getInstance("SHA-256").digest(b); } catch (Exception e) { throw new IllegalStateException(e); }
    }

    /** What is signed for: the kind, the PC's one-time challenge and the page's address. All three are safe inside JSON: checked by the caller. */
    static byte[] clientData(boolean create, String challenge, String origin) {
        if (!challenge.matches("[A-Za-z0-9_-]{16,1024}") || !origin.matches("https?://[A-Za-z0-9.:-]+")) throw new IllegalArgumentException("Unexpected request");
        return ("{\"type\":\"webauthn." + (create ? "create" : "get") + "\",\"challenge\":\"" + challenge + "\",\"origin\":\"" + origin + "\",\"crossOrigin\":false}")
                .getBytes(StandardCharsets.UTF_8);
    }

    /** Sign-in: which address, and that a fingerprint was checked. The counter stays 0, which means "not counted". */
    static byte[] authData(String host) { return authData(host, USER_PRESENT | USER_VERIFIED, new byte[0]); }

    private static byte[] authData(String host, int flags, byte[] more) {
        return ByteBuffer.allocate(37 + more.length).put(sha256(host.getBytes(StandardCharsets.UTF_8))).put((byte) flags).putInt(0).put(more).array();
    }

    /** The bytes to sign. */
    static byte[] toSign(byte[] authData, byte[] clientData) {
        return ByteBuffer.allocate(authData.length + 32).put(authData).put(sha256(clientData)).array();
    }

    /** Registration: the new key's public half, for the PC to keep. */
    static byte[] attestation(String host, byte[] id, ECPublicKey key) {
        ByteArrayOutputStream k = new ByteArrayOutputStream();
        k.write(0xA5);                                   // a map of 5
        k.write(0x01); k.write(0x02);                    // kind: elliptic curve
        k.write(0x03); k.write(0x26);                    // algorithm: ES256 (-7)
        k.write(0x20); k.write(0x01);                    // curve: P-256
        k.write(0x21); bytes(k, fixed(key.getW().getAffineX()));
        k.write(0x22); bytes(k, fixed(key.getW().getAffineY()));
        byte[] cose = k.toByteArray();
        byte[] more = ByteBuffer.allocate(18 + id.length + cose.length).put(new byte[16]).putShort((short) id.length).put(id).put(cose).array();
        byte[] auth = authData(host, USER_PRESENT | USER_VERIFIED | HAS_KEY, more);
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        o.write(0xA3);
        text(o, "fmt"); text(o, "none");
        text(o, "attStmt"); o.write(0xA0);
        text(o, "authData"); bytes(o, auth);
        return o.toByteArray();
    }

    private static byte[] fixed(BigInteger v) {
        byte[] b = v.toByteArray(), out = new byte[32];
        int n = Math.min(b.length, 32);
        System.arraycopy(b, b.length - n, out, 32 - n, n);
        return out;
    }
    private static void text(ByteArrayOutputStream o, String s) { o.write(0x60 | s.length()); byte[] b = s.getBytes(StandardCharsets.US_ASCII); o.write(b, 0, b.length); }
    private static void bytes(ByteArrayOutputStream o, byte[] b) {
        if (b.length < 256) { o.write(0x58); o.write(b.length); } else { o.write(0x59); o.write(b.length >> 8); o.write(b.length); }
        o.write(b, 0, b.length);
    }
}
