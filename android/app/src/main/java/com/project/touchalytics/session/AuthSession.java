package com.project.touchalytics.session;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.TreeMap;

/**
 * Continuous authentication for one login session (Req 8.4, SDD 9.1). Pure Java.
 *
 * <p>Each verification stroke takes a {@link Ticket} (its sequence number and the session epoch)
 * before its /authenticate call. When the answer returns, {@link #onResult} counts it and feeds
 * the window. "No result" (network failure, 400, 503) counts as nothing (Req 8.4.2.2). Locking
 * bumps the epoch, so answers still in flight are ignored. Re-login builds a new session, so no
 * earlier answer can reach it.
 *
 * <p>In an evaluation session (a swiper label is set) results are counted but never lock, so the
 * recorded session runs long enough to be replayed at any K and N (Req 8.4.5).
 */
public final class AuthSession {

    public enum Result { MATCH, MISMATCH, NO_RESULT }

    /** Identifies one /authenticate call and the stroke it checks. */
    public static final class Ticket {
        public final int epoch;
        public final long sequence;
        public final String clientStrokeId;

        Ticket(int epoch, long sequence, String clientStrokeId) {
            this.epoch = epoch;
            this.sequence = sequence;
            this.clientStrokeId = clientStrokeId;
        }
    }

    /** Everything needed to rebuild the session after process death (Req 4.4.5). */
    public static final class Snapshot {
        public int epoch;
        public long nextSequence;
        public int matches;
        public int nonMatches;
        public boolean locked;
        public long[] windowSequences = new long[0];
        public boolean[] windowMatches = new boolean[0];
        /** Parallel to windowSequences; null entries for results without a stroke ID. */
        public String[] windowStrokeIds = new String[0];
    }

    private AuthWindow window;
    private final TreeMap<Long, String> strokeIds = new TreeMap<>();  // window sequence -> clientStrokeId
    private int epoch;
    private long nextSequence;
    private int matches;
    private int nonMatches;
    private boolean evaluation;

    public AuthSession(AuthPolicy policy) {
        this.window = new AuthWindow(policy);
    }

    public static AuthSession restore(AuthPolicy policy, Snapshot s) {
        AuthSession session = new AuthSession(policy);
        session.window = AuthWindow.restore(policy, s.windowSequences, s.windowMatches, s.locked);
        session.epoch = s.epoch;
        session.nextSequence = s.nextSequence;
        session.matches = s.matches;
        session.nonMatches = s.nonMatches;
        for (int i = 0; i < s.windowSequences.length && i < s.windowStrokeIds.length; i++) {
            if (s.windowStrokeIds[i] != null) {
                session.strokeIds.put(s.windowSequences[i], s.windowStrokeIds[i]);
            }
        }
        session.pruneIds();
        return session;
    }

    public synchronized Snapshot snapshot() {
        Snapshot s = new Snapshot();
        s.epoch = epoch;
        s.nextSequence = nextSequence;
        s.matches = matches;
        s.nonMatches = nonMatches;
        s.locked = window.isLocked();
        s.windowSequences = window.sequences();
        s.windowMatches = window.matches();
        s.windowStrokeIds = new String[s.windowSequences.length];
        for (int i = 0; i < s.windowSequences.length; i++) {
            s.windowStrokeIds[i] = strokeIds.get(s.windowSequences[i]);
        }
        return s;
    }

    /** The next verification stroke's ticket, in capture order. */
    public synchronized Ticket next() {
        return next(null);
    }

    /** @param clientStrokeId the uploaded stroke this result is about, reported if the window locks (D13) */
    public synchronized Ticket next(String clientStrokeId) {
        return new Ticket(epoch, nextSequence++, clientStrokeId);
    }

    /** @return true only for the result that locks the session */
    public synchronized boolean onResult(Ticket ticket, Result result) {
        if (ticket.epoch != epoch || window.isLocked() || result == Result.NO_RESULT) {
            return false;
        }
        boolean match = result == Result.MATCH;
        if (match) {
            matches++;
        } else {
            nonMatches++;
        }
        if (evaluation) {
            return false;
        }
        if (ticket.clientStrokeId != null) {
            strokeIds.put(ticket.sequence, ticket.clientStrokeId);
        }
        boolean lockedNow = window.add(ticket.sequence, match);
        pruneIds();
        return lockedIf(lockedNow);
    }

    /** The strokes whose results are in the window, oldest first: the ones a lock excludes (D13). */
    public synchronized List<String> windowStrokeIds() {
        List<String> ids = new ArrayList<>();
        for (long seq : window.sequences()) {
            String id = strokeIds.get(seq);
            if (id != null) {
                ids.add(id);
            }
        }
        return ids;
    }

    private void pruneIds() {
        long[] kept = window.sequences();
        strokeIds.keySet().removeIf(seq -> Arrays.binarySearch(kept, seq) < 0);
    }

    /** New K and N, applied at once (Req 8.4.4). @return true if the session locks now */
    public synchronized boolean setPolicy(AuthPolicy policy) {
        if (window.isLocked()) {
            return false;
        }
        if (evaluation) {
            window = new AuthWindow(policy);  // unused while evaluating; never locks
            strokeIds.clear();
            return false;
        }
        boolean lockedNow = window.setPolicy(policy);
        pruneIds();
        return lockedIf(lockedNow);
    }

    /** Evaluation sessions record results but never lock. Turning it off starts a fresh window. */
    public synchronized void setEvaluation(boolean evaluation) {
        if (this.evaluation && !evaluation && !window.isLocked()) {
            window = new AuthWindow(window.policy());
            strokeIds.clear();
        }
        this.evaluation = evaluation;
    }

    private boolean lockedIf(boolean lockedNow) {
        if (lockedNow) {
            epoch++;
        }
        return lockedNow;
    }

    public synchronized boolean isLocked() {
        return window.isLocked();
    }

    public synchronized int matches() {
        return matches;
    }

    public synchronized int nonMatches() {
        return nonMatches;
    }

    public synchronized String window() {
        return window.describe();
    }

    public synchronized AuthPolicy policy() {
        return window.policy();
    }
}
