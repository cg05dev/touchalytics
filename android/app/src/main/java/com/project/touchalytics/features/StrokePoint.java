package com.project.touchalytics.features;

/**
 * One touch sample of a stroke, as delivered by SwipeCapture (docs/feature-definitions.md §1).
 *
 * <p>Immutable. Units: x and y in pixels (view coordinates), t in milliseconds
 * ({@code MotionEvent} event time), orientation in radians. Pressure and size are the raw
 * {@code MotionEvent} values.
 */
public final class StrokePoint {

    public final double x;
    public final double y;
    public final double t;
    public final double pressure;
    public final double size;
    public final double orientation;

    public StrokePoint(double x, double y, double t, double pressure, double size, double orientation) {
        this.x = x;
        this.y = y;
        this.t = t;
        this.pressure = pressure;
        this.size = size;
        this.orientation = orientation;
    }

    @Override
    public String toString() {
        return "StrokePoint{x=" + x + ", y=" + y + ", t=" + t + ", pressure=" + pressure
                + ", size=" + size + ", orientation=" + orientation + '}';
    }
}
