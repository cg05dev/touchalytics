package com.project.touchalytics.usecase;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Use-case names (Req 2.4.4.1) and the game's hit test. */
public class UseCaseRegistryTest {
    @Test
    public void offersTheThreeRequiredUseCasesNewsFirst() {
        List<String> names = new ArrayList<>();
        for (UseCase u : UseCaseRegistry.ALL) {
            names.add(u.name());
        }
        assertEquals("news", names.get(0));
        assertTrue(names.contains("image-comparison"));
        assertTrue(names.contains("swipe-game"));
    }

    @Test
    public void namesMatchTheContractPatternAndAreUnique() {
        Set<String> seen = new HashSet<>();
        for (UseCase u : UseCaseRegistry.ALL) {
            assertTrue(u.name(), u.name().matches("^[a-z][a-z0-9-]{1,31}$"));
            assertTrue("duplicate " + u.name(), seen.add(u.name()));
            assertFalse(u.label().isEmpty());
        }
    }

    @Test
    public void unknownNamesFallBackToTheDefault() {
        assertEquals(0, UseCaseRegistry.indexOf("not-registered"));
        assertEquals(2, UseCaseRegistry.indexOf("swipe-game"));
    }

    @Test
    public void aSwipeThroughATargetSlicesIt() {
        assertTrue(GameGeometry.segmentHitsCircle(0, 0, 100, 0, 50, 5, 10));
        assertTrue("an endpoint inside counts", GameGeometry.segmentHitsCircle(0, 0, 45, 0, 50, 0, 10));
        assertFalse(GameGeometry.segmentHitsCircle(0, 0, 100, 0, 50, 20, 10));
        assertFalse("beyond the end", GameGeometry.segmentHitsCircle(0, 0, 30, 0, 50, 0, 10));
        assertTrue("a zero-length segment is a point", GameGeometry.segmentHitsCircle(50, 3, 50, 3, 50, 0, 10));
    }
}
