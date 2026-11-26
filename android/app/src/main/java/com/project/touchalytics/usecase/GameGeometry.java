package com.project.touchalytics.usecase;

/** The swipe game's hit test, kept apart from the view so it runs in JVM tests. */
final class GameGeometry {
    private GameGeometry() {
    }

    /** Does the segment from (x1, y1) to (x2, y2) pass within {@code r} of (cx, cy)? */
    static boolean segmentHitsCircle(float x1, float y1, float x2, float y2, float cx, float cy, float r) {
        float dx = x2 - x1;
        float dy = y2 - y1;
        float lengthSq = dx * dx + dy * dy;
        float t = lengthSq == 0 ? 0 : ((cx - x1) * dx + (cy - y1) * dy) / lengthSq;
        t = Math.max(0, Math.min(1, t));
        float px = x1 + t * dx - cx;
        float py = y1 + t * dy - cy;
        return px * px + py * py <= r * r;
    }
}
