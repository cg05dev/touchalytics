package com.project.touchalytics.capture;

import com.project.touchalytics.features.StrokePoint;

import java.util.ArrayList;
import java.util.List;

/**
 * Assembles strokes from touch samples (SDD 3.1). It has no Android imports so it runs in JVM
 * tests; {@link SwipeCaptureLayout} reads each {@code MotionEvent} and feeds it here.
 *
 * <p>Rules: one stroke is one finger from down to up. A second finger or a cancel discards the
 * stroke in progress, and nothing is recorded until the next down. Strokes are not filtered by
 * length here; the extractor rejects strokes under 4 points (Req 4.4.2.1).
 *
 * <p>Not thread-safe: call it from the UI thread only.
 */
public final class StrokeRecorder {
    private List<StrokePoint> points;  // null when no stroke is in progress
    private String useCase;
    private int rotation;
    private long wallClockOffsetMs;

    /**
     * Starts a stroke, discarding any unfinished one.
     *
     * @param wallClockOffsetMs UTC epoch ms minus event-time ms, measured now
     */
    public void down(StrokePoint first, String useCase, int rotation, long wallClockOffsetMs) {
        if (useCase == null) {
            throw new IllegalStateException("no active use case");
        }
        points = new ArrayList<>();
        points.add(first);
        this.useCase = useCase;
        this.rotation = rotation;
        this.wallClockOffsetMs = wallClockOffsetMs;
    }

    /** Adds a sample to the stroke in progress; ignored when there is none. */
    public void move(StrokePoint point) {
        if (points != null) {
            points.add(point);
        }
    }

    /**
     * Finishes the stroke in progress.
     *
     * @return the stroke, or null if there was none (never started, or discarded)
     */
    public CapturedStroke up(StrokePoint last) {
        if (points == null) {
            return null;
        }
        points.add(last);
        CapturedStroke stroke = new CapturedStroke(points, useCase, rotation, wallClockOffsetMs);
        points = null;
        return stroke;
    }

    /** Discards the stroke in progress (second finger or ACTION_CANCEL). */
    public void cancel() {
        points = null;
    }

    public boolean isRecording() {
        return points != null;
    }
}
