package com.project.touchalytics.session;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.capture.StrokeRecorder;
import com.project.touchalytics.features.StrokePoint;

import org.junit.Test;

import java.util.OptionalDouble;

/** The stroke flow of SDD 5.1: drop, or build an upload; feature 28 across strokes. */
public class StrokeProcessorTest {

    private static CapturedStroke swipe(double t0, int samples) {
        StrokeRecorder r = new StrokeRecorder();
        r.down(new StrokePoint(100, 1000, t0, 0.5, 0.1, 0), "news", 0, 0);
        for (int i = 1; i < samples - 1; i++) {
            r.move(new StrokePoint(100 + 4 * i, 1000 - 40 * i, t0 + 8 * i, 0.5, 0.1, 0));
        }
        int last = samples - 1;
        return r.up(new StrokePoint(100 + 4 * last, 1000 - 40 * last, t0 + 8 * last, 0.5, 0.1, 0));
    }

    private static double interStrokeTime(StrokeProcessor.Outcome o) {
        return o.features.get("interStrokeTime").getAsDouble();
    }

    @Test
    public void theFirstStrokeAfterLoginHasNoInterStrokeTime() {
        StrokeProcessor p = new StrokeProcessor(OptionalDouble.empty());
        StrokeProcessor.Outcome o = p.process(swipe(1000, 8), "id-1", "Pixel");
        assertTrue(o.accepted);
        assertEquals(0, interStrokeTime(o), 0);
        assertEquals(1056, p.previousEndT().getAsDouble(), 0);
    }

    @Test
    public void laterStrokesMeasureFromThePreviousAcceptedStroke() {
        StrokeProcessor p = new StrokeProcessor(OptionalDouble.empty());
        p.process(swipe(1000, 8), "id-1", null);            // ends at 1056
        StrokeProcessor.Outcome tap = p.process(swipe(1300, 2), "id-2", null);
        assertFalse("a 2-point touch is dropped", tap.accepted);
        assertNotNull(tap.rejectionReason);
        StrokeProcessor.Outcome o = p.process(swipe(1500, 8), "id-3", null);
        assertEquals("the dropped stroke does not move the anchor", 444, interStrokeTime(o), 0);
    }

    @Test
    public void restoredStateContinuesTheSession() {
        StrokeProcessor p = new StrokeProcessor(OptionalDouble.of(900));
        assertEquals(100, interStrokeTime(p.process(swipe(1000, 8), "id", null)), 0);
    }

    @Test
    public void theUploadAndTheAuthenticationUseTheSameFeatures() {
        StrokeProcessor.Outcome o = new StrokeProcessor(OptionalDouble.empty()).process(swipe(0, 6), "abc", null);
        assertEquals("abc", o.clientStrokeId);
        assertEquals("abc", o.strokeInput.get("clientStrokeId").getAsString());
        assertEquals(o.strokeInput.get("features"), o.features);
    }
}
