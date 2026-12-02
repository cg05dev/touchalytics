package com.project.touchalytics.capture;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import com.project.touchalytics.features.StrokePoint;

import org.junit.Test;

/** SwipeCapture's stroke assembly (SDD 3.1, TC-SC-04). */
public class StrokeRecorderTest {
    private static StrokePoint at(double t) {
        return new StrokePoint(t, 2 * t, t, 0.5, 0.1, 0);
    }

    @Test
    public void recordsEverySampleFromDownToUpInOrder() {
        StrokeRecorder r = new StrokeRecorder();
        r.down(at(100), "news", 1, 5_000);
        r.move(at(108));
        r.move(at(116));
        CapturedStroke s = r.up(at(124));
        assertEquals(4, s.points().size());
        assertEquals(100, s.points().get(0).t, 0);
        assertEquals(124, s.points().get(3).t, 0);
        assertEquals("news", s.useCase());
        assertEquals(1, s.rotation());
        assertFalse(r.isRecording());
    }

    @Test
    public void convertsFirstAndLastEventTimeToWallClock() {
        StrokeRecorder r = new StrokeRecorder();
        r.down(at(100.4), "news", 0, 1_700_000_000_000L);
        CapturedStroke s = r.up(at(150.6));
        assertEquals(1_700_000_000_100L, s.startWallMs());
        assertEquals(1_700_000_000_151L, s.endWallMs());
    }

    @Test
    public void cancelDiscardsTheStrokeAndLaterSamplesUntilTheNextDown() {
        StrokeRecorder r = new StrokeRecorder();
        r.down(at(0), "swipe-game", 0, 0);
        r.move(at(8));
        r.cancel();
        r.move(at(16));
        assertNull(r.up(at(24)));
        r.down(at(40), "swipe-game", 0, 0);
        assertEquals(2, r.up(at(48)).points().size());
    }

    @Test
    public void upWithoutDownGivesNothing() {
        assertNull(new StrokeRecorder().up(at(1)));
    }

    @Test
    public void aNewDownStartsAFreshStroke() {
        StrokeRecorder r = new StrokeRecorder();
        r.down(at(0), "news", 0, 0);
        r.move(at(8));
        r.down(at(100), "image-comparison", 0, 0);
        CapturedStroke s = r.up(at(108));
        assertEquals(2, s.points().size());
        assertEquals("image-comparison", s.useCase());
    }

    @Test(expected = UnsupportedOperationException.class)
    public void theFinishedStrokeIsImmutable() {
        StrokeRecorder r = new StrokeRecorder();
        r.down(at(0), "news", 0, 0);
        r.up(at(8)).points().add(at(9));
    }

    @Test(expected = IllegalStateException.class)
    public void aStrokeNeedsAUseCase() {
        new StrokeRecorder().down(at(0), null, 0, 0);
    }

    @Test
    public void isRecordingBetweenDownAndUp() {
        StrokeRecorder r = new StrokeRecorder();
        assertFalse(r.isRecording());
        r.down(at(0), "news", 0, 0);
        assertTrue(r.isRecording());
    }
}
