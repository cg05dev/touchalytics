package com.project.touchalytics.session;

import static com.project.touchalytics.session.AuthSession.Result.MATCH;
import static com.project.touchalytics.session.AuthSession.Result.MISMATCH;
import static com.project.touchalytics.session.AuthSession.Result.NO_RESULT;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.util.Arrays;
import java.util.Collections;

import org.junit.Test;

/** The session controller (TC-CA-02, Req 8.4.2.2, 8.4.3, 8.4.4). */
public class AuthSessionTest {

    private static boolean feed(AuthSession s, AuthSession.Result r) {
        return s.onResult(s.next(), r);
    }

    @Test
    public void theWindowNamesItsStrokesForTheLockReport() {
        AuthSession s = new AuthSession(new AuthPolicy(2, 3));
        String[] ids = {"s0", "s1", "s2", "s3"};
        AuthSession.Ticket[] t = new AuthSession.Ticket[4];
        for (int i = 0; i < 4; i++) {
            t[i] = s.next(ids[i]);
        }
        s.onResult(t[0], MATCH);
        s.onResult(t[2], NO_RESULT);              // no result: not in the window, not reported
        s.onResult(t[1], MATCH);
        assertEquals(Arrays.asList("s0", "s1"), s.windowStrokeIds());

        s = new AuthSession(new AuthPolicy(2, 3));
        for (int i = 0; i < 4; i++) {
            t[i] = s.next(ids[i]);
        }
        s.onResult(t[0], MATCH);
        s.onResult(t[1], MISMATCH);
        s.onResult(t[2], MATCH);
        assertTrue(s.onResult(t[3], MISMATCH));    // window s1 s2 s3 holds 2 of 3: locks
        assertEquals(Arrays.asList("s1", "s2", "s3"), s.windowStrokeIds());
    }

    @Test
    public void windowStrokeIdsSurviveASnapshot() {
        AuthSession s = new AuthSession(new AuthPolicy(3, 3));
        s.onResult(s.next("a"), MATCH);
        s.onResult(s.next("b"), MISMATCH);
        AuthSession r = AuthSession.restore(new AuthPolicy(3, 3), s.snapshot());
        assertEquals(Arrays.asList("a", "b"), r.windowStrokeIds());
    }

    @Test
    public void anEvaluationSessionReportsNoStrokes() {
        AuthSession s = new AuthSession(new AuthPolicy(1, 1));
        s.setEvaluation(true);
        assertFalse(s.onResult(s.next("a"), MISMATCH));
        assertEquals(Collections.emptyList(), s.windowStrokeIds());
    }

    @Test
    public void ticketsAreNumberedInCaptureOrder() {
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        assertEquals(0, s.next().sequence);
        assertEquals(1, s.next().sequence);
        assertEquals(2, s.next().sequence);
    }

    @Test
    public void outOfOrderAnswersAreOrderedBySequence() {  // TC-CA-02a
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        AuthSession.Ticket t3 = s.next();
        AuthSession.Ticket t4 = s.next();
        AuthSession.Ticket t5 = s.next();
        s.onResult(t5, MISMATCH);
        s.onResult(t3, MATCH);
        s.onResult(t4, MISMATCH);
        assertEquals("MXX", s.window());
    }

    @Test
    public void failuresAndServiceErrorsAddNothing() {  // TC-CA-02c
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        for (int i = 0; i < 7; i++) {
            assertFalse(feed(s, NO_RESULT));  // 5 network failures and 2 HTTP 503s
        }
        for (int i = 0; i < 4; i++) {
            feed(s, MISMATCH);
        }
        assertEquals("XXXX", s.window());
        assertFalse(s.isLocked());
        assertEquals(0, s.matches());
        assertEquals(4, s.nonMatches());
    }

    @Test
    public void answersStillInFlightWhenTheSessionLocksAreIgnored() {  // TC-CA-02b
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        AuthSession.Ticket late = s.next();
        for (int i = 0; i < 4; i++) {
            feed(s, MISMATCH);
        }
        assertTrue("the 5th mismatch locks", feed(s, MISMATCH));
        assertFalse(s.onResult(late, MATCH));
        assertEquals(0, s.matches());
        assertEquals(5, s.nonMatches());
    }

    @Test
    public void theLockSignalFiresOnce() {
        AuthSession s = new AuthSession(new AuthPolicy(2, 3));
        assertFalse(feed(s, MISMATCH));
        assertTrue(feed(s, MISMATCH));
        assertFalse(feed(s, MISMATCH));
        assertTrue(s.isLocked());
    }

    @Test
    public void changingThePolicyAppliesWithoutAFreshSession() {  // TC-CA-03, unit part
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        feed(s, MISMATCH);
        feed(s, MATCH);
        feed(s, MISMATCH);
        assertFalse(s.isLocked());
        assertTrue(s.setPolicy(new AuthPolicy(2, 3)));
        assertTrue(s.isLocked());
    }

    @Test
    public void evaluationSessionsCountButNeverLock() {
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        s.setEvaluation(true);
        for (int i = 0; i < 20; i++) {
            assertFalse(feed(s, MISMATCH));
        }
        assertFalse(s.setPolicy(new AuthPolicy(1, 1)));
        assertFalse(s.isLocked());
        assertEquals(20, s.nonMatches());
        s.setEvaluation(false);
        assertEquals("ending evaluation starts a fresh window", "", s.window());
        assertFalse(feed(s, MATCH));
        assertTrue("the (1, 1) policy set while evaluating applies afterwards", feed(s, MISMATCH));
    }

    @Test
    public void aSnapshotRestoresEverything() {
        AuthSession s = new AuthSession(AuthPolicy.defaults());
        feed(s, MATCH);
        feed(s, MISMATCH);
        AuthSession r = AuthSession.restore(AuthPolicy.defaults(), s.snapshot());
        assertEquals("MX", r.window());
        assertEquals(1, r.matches());
        assertEquals(1, r.nonMatches());
        assertEquals(2, r.next().sequence);
    }

    @Test
    public void aRestoredLockedSessionStaysLocked() {
        AuthSession s = new AuthSession(new AuthPolicy(1, 1));
        AuthSession.Ticket before = s.next();
        feed(s, MISMATCH);
        AuthSession r = AuthSession.restore(new AuthPolicy(1, 1), s.snapshot());
        assertTrue(r.isLocked());
        assertFalse(r.onResult(before, MATCH));
    }
}
