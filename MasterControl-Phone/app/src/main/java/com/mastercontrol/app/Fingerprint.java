package com.mastercontrol.app;

import android.app.Activity;
import android.content.SharedPreferences;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.net.Uri;
import android.os.CancellationSignal;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.Signature;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;

/** Registers this phone and signs in with it. The secret key is made inside the phone's secure chip, never leaves it, and every use needs a fingerprint. */
final class Fingerprint {
    interface Done { void ok(JSONObject answer); void failed(String kind, String message); }

    private final Activity activity;
    private final SharedPreferences prefs;
    private CancellationSignal open;

    Fingerprint(Activity a, SharedPreferences p) { activity = a; prefs = p; }

    private static String alias(String origin, String id) { return "signin " + origin + " " + id; }

    void create(String origin, JSONObject o, Done done) {
        try {
            String host = Uri.parse(origin).getHost(), mine = prefs.getString("key " + origin, null);
            if (mine != null && lists(o.optJSONArray("excludeCredentials"), mine) && store().containsAlias(alias(origin, mine))) {
                done.failed("InvalidStateError", "This phone is already registered"); return;
            }
            if (!ready(done)) return;
            byte[] id = new byte[32]; new SecureRandom().nextBytes(id); String name = Passkey.b64(id);
            byte[] client = Passkey.clientData(true, o.getString("challenge"), origin);
            KeyPairGenerator g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore");
            g.initialize(new KeyGenParameterSpec.Builder(alias(origin, name), KeyProperties.PURPOSE_SIGN)
                    .setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1")).setDigests(KeyProperties.DIGEST_SHA256)
                    .setUserAuthenticationRequired(true).setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
                    .setInvalidatedByBiometricEnrollment(true).build());
            ECPublicKey pub = (ECPublicKey) g.generateKeyPair().getPublic();
            ask(origin, name, R.string.finger_new, new byte[]{1}, done, sig -> {
                if (mine != null) try { store().deleteEntry(alias(origin, mine)); } catch (Exception e) { /* an old key that can stay */ }
                prefs.edit().putString("key " + origin, name).apply();
                return new JSONObject().put("id", name).put("clientDataJSON", Passkey.b64(client)).put("attestationObject", Passkey.b64(Passkey.attestation(host, id, pub)));
            });
        } catch (Exception e) { done.failed("Error", "The fingerprint key couldn't be made"); }
    }

    void get(String origin, JSONObject o, Done done) {
        try {
            String host = Uri.parse(origin).getHost(), id = prefs.getString("key " + origin, null);
            if (id == null || !lists(o.optJSONArray("allowCredentials"), id) || !store().containsAlias(alias(origin, id))) {
                done.failed("Error", "This app isn't registered yet. Tap \"Register this phone\""); return;
            }
            if (!ready(done)) return;
            byte[] client = Passkey.clientData(false, o.getString("challenge"), origin), auth = Passkey.authData(host);
            ask(origin, id, R.string.finger_use, Passkey.toSign(auth, client), done, sig -> new JSONObject().put("id", id).put("clientDataJSON", Passkey.b64(client))
                    .put("authenticatorData", Passkey.b64(auth)).put("signature", Passkey.b64(sig)));
        } catch (Exception e) { done.failed("Error", "The fingerprint check couldn't start"); }
    }

    private interface Answer { JSONObject make(byte[] signature) throws JSONException; }

    private void ask(String origin, String id, int text, byte[] data, Done done, Answer answer) throws Exception {
        Signature s = Signature.getInstance("SHA256withECDSA");
        try { s.initSign((PrivateKey) store().getKey(alias(origin, id), null)); }
        catch (KeyPermanentlyInvalidatedException e) {
            store().deleteEntry(alias(origin, id)); prefs.edit().remove("key " + origin).apply();
            done.failed("Error", "The phone's fingerprints changed. Tap \"Register this phone\" again"); return;
        }
        if (open != null) open.cancel();
        open = new CancellationSignal();
        new BiometricPrompt.Builder(activity).setTitle(activity.getString(R.string.finger_title)).setSubtitle(activity.getString(text))
                .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG).setConfirmationRequired(false)
                .setNegativeButton(activity.getString(R.string.cancel), activity.getMainExecutor(), (d, w) -> done.failed("NotAllowedError", "Cancelled"))
                .build().authenticate(new BiometricPrompt.CryptoObject(s), open, activity.getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
                    @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult r) {
                        try { Signature x = r.getCryptoObject().getSignature(); x.update(data); done.ok(answer.make(x.sign())); }
                        catch (Exception e) { done.failed("Error", "The fingerprint check failed"); }
                    }
                    @Override public void onAuthenticationError(int code, CharSequence m) {
                        if (code == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED || code == BiometricPrompt.BIOMETRIC_ERROR_CANCELED) done.failed("NotAllowedError", "Cancelled");
                        else done.failed("Error", m.toString());
                    }
                });
    }

    private boolean ready(Done done) {
        int r = activity.getSystemService(BiometricManager.class).canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG);
        if (r == BiometricManager.BIOMETRIC_SUCCESS) return true;
        done.failed("Error", r == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED ? "Add a fingerprint in your phone's settings first" : "This phone's fingerprint reader can't be used now");
        return false;
    }

    private static boolean lists(JSONArray a, String id) {
        for (int i = 0; a != null && i < a.length(); i++) if (id.equals(a.optString(i))) return true;
        return false;
    }

    private static KeyStore store() throws Exception { KeyStore k = KeyStore.getInstance("AndroidKeyStore"); k.load(null); return k; }
}
