package com.project.touchalytics.session;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

/** The status strip (Req 4.4.6, TC-SC-09). */
public class SessionStatusTest {
    @Test
    public void enrollmentShowsTheCountAgainstTheRequiredCount() {
        SessionStatus s = new SessionStatus(47, 50, 1, 0, 0, 0);
        assertEquals(SessionStatus.Mode.ENROLLMENT, s.mode);
        assertEquals("Enrollment 47/50 · Pending 1", s.text());
    }

    @Test
    public void reachingTheRequiredCountSwitchesToVerification() {
        SessionStatus s = new SessionStatus(50, 50, 0, 0, 12, 2);
        assertEquals(SessionStatus.Mode.VERIFICATION, s.mode);
        assertEquals("Verification · Match 12 · No match 2 · Pending 0", s.text());
    }

    @Test
    public void failedUploadsAreShownNotHidden() {
        assertEquals("Enrollment 3/50 · Pending 0 · Failed 2", new SessionStatus(3, 50, 0, 2, 0, 0).text());
    }

    @Test
    public void beforeTheFirstCountTheModeIsUnknown() {
        SessionStatus s = new SessionStatus(null, null, 4, 0, 0, 0);
        assertEquals(SessionStatus.Mode.UNKNOWN, s.mode);
        assertEquals("Connecting… · Pending 4", s.text());
    }

    @Test
    public void aLockedSessionSaysSoWhateverTheCount() {
        SessionStatus s = new SessionStatus(80, 50, 3, 0, 9, 5, true, null);
        assertEquals(SessionStatus.Mode.LOCKED, s.mode);
        assertEquals("Locked · log in again", s.text());
    }

    @Test
    public void evaluationSessionsAreMarked() {
        assertEquals("Verification · Match 1 · No match 0 · Pending 0 · Eval: alice",
                new SessionStatus(50, 50, 0, 0, 1, 0, false, "alice").text());
        assertEquals("a blank label is not evaluation", "Enrollment 1/50 · Pending 0",
                new SessionStatus(1, 50, 0, 0, 0, 0, false, "").text());
    }
}
