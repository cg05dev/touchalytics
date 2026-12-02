package com.project.touchalytics.session;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.capture.StrokeRecorder;
import com.project.touchalytics.features.StrokePoint;

import com.google.gson.JsonObject;

import org.junit.Test;

import java.util.ArrayList;
import java.util.List;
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

    /** TC-FX-05: fixture F1 through the recorder and processor once per use case. */
    @Test
    public void theSamePointsGiveTheSameUploadInEveryUseCase() {
        double[][] f1 = {{100, 200, 1000, 0.50, 0.10, 0.0}, {130, 240, 1010, 0.60, 0.12, 0.1},
                {130, 240, 1010, 0.99, 0.99, 0.9}, {190, 300, 1020, 0.70, 0.14, 0.2}, {250, 400, 1040, 0.65, 0.13, 0.3}};
        List<JsonObject> uploads = new ArrayList<>();
        for (String useCase : new String[]{"news", "image-comparison", "swipe-game"}) {
            StrokeRecorder r = new StrokeRecorder();
            CapturedStroke s = null;
            for (int i = 0; i < f1.length; i++) {
                StrokePoint pt = new StrokePoint(f1[i][0], f1[i][1], f1[i][2], f1[i][3], f1[i][4], f1[i][5]);
                if (i == 0) {
                    r.down(pt, useCase, 0, 0);
                } else if (i < f1.length - 1) {
                    r.move(pt);
                } else {
                    s = r.up(pt);
                }
            }
            StrokeProcessor.Outcome o = new StrokeProcessor(OptionalDouble.of(600)).process(s, "id", "Pixel");
            assertTrue(o.accepted);
            assertEquals(400, interStrokeTime(o), 0);
            JsonObject upload = o.strokeInput.deepCopy();
            assertEquals(useCase, upload.remove("useCase").getAsString());
            uploads.add(upload);
        }
        assertEquals(uploads.get(0), uploads.get(1));  // only useCase differs
        assertEquals(uploads.get(0), uploads.get(2));
    }

    @Test
    public void theUploadAndTheAuthenticationUseTheSameFeatures() {
        StrokeProcessor.Outcome o = new StrokeProcessor(OptionalDouble.empty()).process(swipe(0, 6), "abc", null);
        assertEquals("abc", o.clientStrokeId);
        assertEquals("abc", o.strokeInput.get("clientStrokeId").getAsString());
        assertEquals(o.strokeInput.get("features"), o.features);
    }
}
