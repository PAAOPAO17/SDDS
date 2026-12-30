package com.mastercontrol.app;

import static org.junit.Assert.*;
import org.junit.Test;

public class AddressTest {
    @Test public void cleans() {
        assertEquals("https://my-pc.example.ts.net", Address.clean(" https://My-PC.example.ts.net/?x=1#deck "));
        assertEquals("https://my-pc.example.ts.net", Address.clean("my-pc.example.ts.net"));
        assertEquals("https://my-pc.example.ts.net:8443", Address.clean("Master Control https://my-pc.example.ts.net:8443/"));
        assertEquals("https://a.b", Address.clean("https://a.b:443/x"));
    }
    @Test public void refuses() {
        for (String s : new String[]{null, "", "hello", "http://my-pc.example.ts.net", "https://", "https://me:pw@evil.example", "javascript:alert(1)"}) assertNull(s, Address.clean(s));
    }
}
