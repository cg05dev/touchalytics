package com.project.touchalytics.session;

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

    /** Identifies one /authenticate call. */
    public static final class Ticket {
        public final int epoch;
        public final long sequence;

        Ticket(int epoch, long sequence) {
            this.epoch = epoch;
            this.sequence = sequence;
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
    }

    private AuthWindow window;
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
        return s;
    }

    /** The next verification stroke's ticket, in capture order. */
    public synchronized Ticket next() {
        return new Ticket(epoch, nextSequence++);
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
        return lockedIf(window.add(ticket.sequence, match));
    }

    /** New K and N, applied at once (Req 8.4.4). @return true if the session locks now */
    public synchronized boolean setPolicy(AuthPolicy policy) {
        if (window.isLocked()) {
            return false;
        }
        if (evaluation) {
            window = new AuthWindow(policy);  // unused while evaluating; never locks
            return false;
        }
        return lockedIf(window.setPolicy(policy));
    }

    /** Evaluation sessions record results but never lock. Turning it off starts a fresh window. */
    public synchronized void setEvaluation(boolean evaluation) {
        if (this.evaluation && !evaluation && !window.isLocked()) {
            window = new AuthWindow(window.policy());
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
