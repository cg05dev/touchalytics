package com.project.touchalytics.session;

import java.util.Map;
import java.util.TreeMap;

/**
 * The sliding window of Req 8.4.2–8.4.3 (SDD 9.1): the last N authentication results, ordered
 * by the stroke's sequence number rather than by arrival, because responses can arrive out of
 * order. It locks the first time K of them are mismatches, and then accepts nothing more.
 *
 * <p>Pure Java. server/touchalytics_server/replay.py implements the same rule for the offline
 * evaluation; both are checked against src/test/resources/auth-window-cases.json.
 */
public final class AuthWindow {
    private final TreeMap<Long, Boolean> results = new TreeMap<>();  // sequence -> matched
    private AuthPolicy policy;
    private boolean locked;

    public AuthWindow(AuthPolicy policy) {
        this.policy = policy;
    }

    /**
     * Adds one result. A duplicate sequence, or a result older than every result in a full
     * window, changes nothing.
     *
     * @return true only for the result that locks the session
     */
    public boolean add(long sequence, boolean match) {
        if (locked || results.containsKey(sequence)) {
            return false;
        }
        results.put(sequence, match);
        trim();
        return checkLock();
    }

    /** Applies a new K and N at once (Req 8.4.4). @return true if the current window now locks */
    public boolean setPolicy(AuthPolicy policy) {
        this.policy = policy;
        trim();
        return checkLock();
    }

    public AuthPolicy policy() {
        return policy;
    }

    public boolean isLocked() {
        return locked;
    }

    public int size() {
        return results.size();
    }

    public int mismatches() {
        int count = 0;
        for (boolean match : results.values()) {
            if (!match) {
                count++;
            }
        }
        return count;
    }

    /** The window oldest first: M for a match, X for a mismatch. */
    public String describe() {
        StringBuilder s = new StringBuilder();
        for (boolean match : results.values()) {
            s.append(match ? 'M' : 'X');
        }
        return s.toString();
    }

    public long[] sequences() {
        long[] out = new long[results.size()];
        int i = 0;
        for (long seq : results.keySet()) {
            out[i++] = seq;
        }
        return out;
    }

    public boolean[] matches() {
        boolean[] out = new boolean[results.size()];
        int i = 0;
        for (boolean match : results.values()) {
            out[i++] = match;
        }
        return out;
    }

    /** Rebuilds a window saved with {@link #sequences()}, {@link #matches()} and {@link #isLocked()}. */
    public static AuthWindow restore(AuthPolicy policy, long[] sequences, boolean[] matches, boolean locked) {
        AuthWindow w = new AuthWindow(policy);
        for (int i = 0; i < sequences.length; i++) {
            w.results.put(sequences[i], matches[i]);
        }
        w.trim();
        w.locked = locked;
        return w;
    }

    private void trim() {
        while (results.size() > policy.n) {
            results.pollFirstEntry();
        }
    }

    private boolean checkLock() {
        if (!locked && mismatches() >= policy.k) {
            locked = true;
            return true;
        }
        return false;
    }

    @Override
    public String toString() {
        StringBuilder s = new StringBuilder("AuthWindow{" + policy + ", ");
        for (Map.Entry<Long, Boolean> e : results.entrySet()) {
            s.append(e.getKey()).append(e.getValue() ? 'M' : 'X').append(' ');
        }
        return s.append(locked ? "locked}" : "open}").toString();
    }
}
