package com.project.touchalytics.capture;

import com.project.touchalytics.features.StrokePoint;

import java.util.Collections;
import java.util.List;

/**
 * One finished stroke as SwipeCapture recorded it (SDD 3.1): every sample from ACTION_DOWN to
 * ACTION_UP, the use case that produced it, and the display rotation at ACTION_DOWN.
 *
 * <p>Point times are {@code MotionEvent} event times (ms since boot), which is what the feature
 * extractor expects. {@link #startWallMs()} and {@link #endWallMs()} convert the first and last
 * of them to UTC epoch milliseconds for upload (docs/decisions.md D5).
 */
public final class CapturedStroke {
    private final List<StrokePoint> points;
    private final String useCase;
    private final int rotation;
    private final long wallClockOffsetMs;

    CapturedStroke(List<StrokePoint> points, String useCase, int rotation, long wallClockOffsetMs) {
        this.points = Collections.unmodifiableList(points);
        this.useCase = useCase;
        this.rotation = rotation;
        this.wallClockOffsetMs = wallClockOffsetMs;
    }

    public List<StrokePoint> points() {
        return points;
    }

    public String useCase() {
        return useCase;
    }

    /** Display rotation at ACTION_DOWN, 0 to 3 ({@code Surface.ROTATION_*}). */
    public int rotation() {
        return rotation;
    }

    /** Event time of the first sample, in ms since boot. */
    public double firstT() {
        return points.get(0).t;
    }

    /** Event time of the last sample, in ms since boot. */
    public double lastT() {
        return points.get(points.size() - 1).t;
    }

    public long startWallMs() {
        return Math.round(firstT()) + wallClockOffsetMs;
    }

    public long endWallMs() {
        return Math.round(lastT()) + wallClockOffsetMs;
    }
}
