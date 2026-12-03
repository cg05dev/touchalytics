package com.project.touchalytics.session;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

import java.util.LinkedHashMap;
import java.util.Map;

/** The enrollment hint in the status strip (docs/decisions.md D14, D15). */
public class UseCaseProgressTest {
    private static final Map<String, String> LABELS = new LinkedHashMap<>();
    private static final Map<String, String> THREE = new LinkedHashMap<>();

    static {
        LABELS.put("news", "News");
        LABELS.put("swipe-game", "Swipe game");
        THREE.putAll(LABELS);
        THREE.put("maze", "Maze");
    }

    private static Map<String, Integer> counts(int news, int game) {
        Map<String, Integer> m = new LinkedHashMap<>();
        m.put("news", news);
        m.put("swipe-game", game);
        return m;
    }

    @Test
    public void showsTheCurrentUseCaseShare() {
        assertEquals("Swipe game 9/25", UseCaseProgress.of(counts(30, 9), 25, "swipe-game", LABELS).text());
    }

    @Test
    public void aFullUseCaseNamesTheOther() {
        assertEquals("News done, switch to Swipe game", UseCaseProgress.of(counts(30, 9), 25, "news", LABELS).text());
    }

    @Test
    public void withMoreUseCasesTheEmptiestIsNamedAndTiesGoToSelectorOrder() {
        Map<String, Integer> m = counts(17, 0);
        m.put("maze", 0);
        assertEquals("News done, switch to Swipe game", UseCaseProgress.of(m, 17, "news", THREE).text());
        m.put("swipe-game", 5);
        assertEquals("News done, switch to Maze", UseCaseProgress.of(m, 17, "news", THREE).text());
    }

    @Test
    public void aMissingUseCaseCountsZero() {
        Map<String, Integer> m = new LinkedHashMap<>();
        m.put("news", 30);
        assertEquals("Swipe game 0/25", UseCaseProgress.of(m, 25, "swipe-game", LABELS).text());
    }

    @Test
    public void anOlderServerShowsNoHint() {
        assertNull(UseCaseProgress.of(null, 0, "news", LABELS));
        assertNull(UseCaseProgress.of(counts(1, 1), 0, "news", LABELS));
    }

    @Test
    public void theStripCarriesTheHintOnlyInEnrollment() {
        UseCaseProgress p = UseCaseProgress.of(counts(30, 11), 25, "news", LABELS);
        assertEquals("Enrollment 36/50 · News done, switch to Swipe game · Pending 0",
                new SessionStatus(36, 50, 0, 0, 0, 0, false, null, p).text());
        assertEquals("Verification · Match 0 · No match 0 · Pending 0",
                new SessionStatus(50, 50, 0, 0, 0, 0, false, null, p).text());
    }
}
