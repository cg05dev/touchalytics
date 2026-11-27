package com.project.touchalytics.session;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import org.junit.Test;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/** The sliding window (Req 8.4.2–8.4.4, TC-CA-01, TC-CA-03 policy change). */
public class AuthWindowTest {

    @Test
    public void agreesWithTheSharedCases() throws Exception {
        JsonObject root;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("auth-window-cases.json")) {
            assertNotNull(in);
            root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
        }
        int checked = 0;
        for (JsonElement e : root.getAsJsonArray("cases")) {
            JsonObject c = e.getAsJsonObject();
            String name = c.get("name").getAsString();
            AuthWindow w = new AuthWindow(new AuthPolicy(c.get("k").getAsInt(), c.get("n").getAsInt()));
            String results = c.get("results").getAsString();
            JsonObject windowAt = c.getAsJsonObject("windowAt");
            Integer lockAt = null;
            for (int i = 1; i <= results.length(); i++) {
                if (w.add(i, results.charAt(i - 1) == 'M')) {
                    assertNull(name + ": the lock signal fires once", lockAt);
                    lockAt = i;
                }
                JsonElement expected = windowAt.get(String.valueOf(i));
                if (expected != null) {
                    assertEquals(name + " after " + i, expected.getAsString(), w.describe());
                }
            }
            JsonElement expectedLock = c.get("lockAt");
            assertEquals(name, expectedLock.isJsonNull() ? null : expectedLock.getAsInt(), lockAt);
            assertEquals(name, lockAt != null, w.isLocked());
            checked++;
        }
        assertTrue(checked >= 10);
    }

    @Test
    public void ordersResultsBySequenceNotArrival() {
        AuthWindow w = new AuthWindow(AuthPolicy.defaults());
        w.add(5, false);
        w.add(3, true);
        w.add(4, false);
        assertArrayEquals(new long[]{3, 4, 5}, w.sequences());
        assertEquals("MXX", w.describe());
    }

    @Test
    public void aLateResultOlderThanAFullWindowIsDropped() {
        AuthWindow w = new AuthWindow(new AuthPolicy(3, 3));
        w.add(10, true);
        w.add(11, true);
        w.add(12, true);
        assertFalse(w.add(9, false));
        assertEquals("MMM", w.describe());
        assertEquals(0, w.mismatches());
    }

    @Test
    public void aDuplicateSequenceIsIgnored() {
        AuthWindow w = new AuthWindow(AuthPolicy.defaults());
        w.add(1, true);
        w.add(1, false);
        assertEquals("M", w.describe());
    }

    @Test
    public void aSmallerPolicyAppliesAtOnceAndCanLock() {
        AuthWindow w = new AuthWindow(AuthPolicy.defaults());
        for (int i = 1; i <= 8; i++) {
            w.add(i, i % 2 == 0);  // XMXMXMXM: 4 of 8, open
        }
        assertFalse(w.isLocked());
        assertFalse("(3, 5) keeps MXMXM: 2 mismatches", w.setPolicy(new AuthPolicy(3, 5)));
        assertEquals("MXMXM", w.describe());
        assertTrue("(2, 5) locks on the same window", w.setPolicy(new AuthPolicy(2, 5)));
    }

    @Test
    public void restoringKeepsTheWindowAndTheLock() {
        AuthWindow w = new AuthWindow(AuthPolicy.defaults());
        w.add(1, false);
        w.add(2, true);
        AuthWindow copy = AuthWindow.restore(AuthPolicy.defaults(), w.sequences(), w.matches(), false);
        assertEquals("XM", copy.describe());
        AuthWindow locked = AuthWindow.restore(AuthPolicy.defaults(), new long[0], new boolean[0], true);
        assertTrue(locked.isLocked());
        assertFalse("a locked window takes nothing", locked.add(1, false));
    }

    @Test
    public void policyLimits() {
        assertNull(AuthPolicy.validate(5, 8));
        assertNull(AuthPolicy.validate(1, 1));
        assertNull(AuthPolicy.validate(50, 50));
        for (int[] bad : new int[][]{{0, 8}, {9, 8}, {-1, 8}, {1, 0}, {1, 51}}) {
            assertNotNull(bad[0] + "," + bad[1], AuthPolicy.validate(bad[0], bad[1]));
        }
        assertEquals(new AuthPolicy(5, 8), AuthPolicy.defaults());
    }

    @Test(expected = IllegalArgumentException.class)
    public void anInvalidPolicyCannotBeBuilt() {
        new AuthPolicy(6, 5);
    }

}
