package com.project.touchalytics.features;

import static com.project.touchalytics.features.FeatureName.*;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Objects;
import java.util.OptionalDouble;

/**
 * Computes the 30 stroke features of Req 3.4.1 from the raw touch samples of one stroke.
 *
 * <p>Every formula follows docs/feature-definitions.md; section numbers below refer to that
 * document. The same extractor serves every use case (Req 3.4.4): it sees only points, never the
 * screen that produced them. It has no Android dependencies, so it runs in JVM unit tests.
 *
 * <p>Stateless and thread-safe. The caller tracks the end time of the previous accepted stroke.
 */
public final class StrokeFeatureExtractor {

    /** Fewer points than this after cleaning and the stroke is rejected (§2, Req 4.4.2.1). */
    public static final int MIN_POINTS = 4;

    private StrokeFeatureExtractor() {
    }

    /**
     * Extracts the features of one stroke.
     *
     * @param rawPoints every sample from ACTION_DOWN to ACTION_UP, in delivery order, including
     *     the historical samples of each ACTION_MOVE (§1)
     * @param previousStrokeEndT end time (ms) of this user's previous accepted stroke in this
     *     login session, or empty for the first stroke after login (§4, feature 28)
     * @param phoneOrientation display rotation at ACTION_DOWN: 0, 1, 2 or 3 (Surface.ROTATION_*)
     * @return the 30 features, or the reason the stroke was rejected
     */
    public static ExtractionResult extract(List<StrokePoint> rawPoints, OptionalDouble previousStrokeEndT,
                                           int phoneOrientation) {
        Objects.requireNonNull(rawPoints, "rawPoints");
        Objects.requireNonNull(previousStrokeEndT, "previousStrokeEndT");
        if (phoneOrientation < 0 || phoneOrientation > 3) {
            throw new IllegalArgumentException("phoneOrientation must be 0-3, was " + phoneOrientation);
        }

        // §2 step 1: drop repeated or backwards timestamps, so every segment has dt > 0.
        List<StrokePoint> pts = clean(rawPoints);
        int n = pts.size();
        if (n < MIN_POINTS) {
            return ExtractionResult.rejected("fewer than " + MIN_POINTS + " points after cleaning (" + n + ")");
        }
        StrokePoint first = pts.get(0);
        StrokePoint last = pts.get(n - 1);

        // §3: per-segment length, angle and time, for segments i = 1 .. n-1.
        double[] segLength = new double[n - 1];
        double[] segAngle = new double[n - 1];
        double[] segDt = new double[n - 1];
        for (int i = 1; i < n; i++) {
            double dx = pts.get(i).x - pts.get(i - 1).x;
            double dy = pts.get(i).y - pts.get(i - 1).y;
            segLength[i - 1] = Math.hypot(dx, dy);
            segAngle[i - 1] = Math.atan2(dy, dx);
            segDt[i - 1] = pts.get(i).t - pts.get(i - 1).t;
        }

        // §3: end-to-end line E and its length D; trajectory length L; duration T.
        double ex = last.x - first.x;
        double ey = last.y - first.y;
        double endToEnd = Math.hypot(ex, ey);
        double length = sum(segLength);
        double duration = last.t - first.t;
        if (endToEnd == 0) {
            return ExtractionResult.rejected("zero-length end-to-end line");
        }
        if (length == 0) {
            return ExtractionResult.rejected("zero trajectory length");
        }

        double[] velocity = velocities(segLength, segDt);
        double[] acceleration = accelerations(velocity, segDt);
        double[] deviation = deviations(pts, ex, ey, endToEnd);

        double sumCos = 0;
        double sumSin = 0;
        for (double a : segAngle) {
            sumCos += Math.cos(a);
            sumSin += Math.sin(a);
        }

        StrokePoint mid = pts.get(n / 2);  // §3: mid point is index floor(n/2)

        // Feature 28: 0 for the first stroke of a session; a negative gap means the clock or the
        // caller is wrong, so the stroke is rejected rather than sent with a bad value.
        double interStroke = previousStrokeEndT.isPresent() ? first.t - previousStrokeEndT.getAsDouble() : 0.0;
        if (interStroke < 0) {
            return ExtractionResult.rejected("stroke starts before the previous one ended");
        }

        // §4: the 30 features.
        FeatureVector.Builder f = new FeatureVector.Builder()
                .set(START_X, first.x)
                .set(START_Y, first.y)
                .set(STOP_X, last.x)
                .set(STOP_Y, last.y)
                .set(MID_STROKE_PRESSURE, mid.pressure)
                .set(MID_STROKE_AREA, mid.size)
                .set(MID_STROKE_FINGER_ORIENTATION, mid.orientation)
                .set(DIRECTION_END_TO_END, Math.atan2(ey, ex))
                .set(AVERAGE_DIRECTION, Math.atan2(sumSin, sumCos))
                .set(AVERAGE_VELOCITY, length / duration)
                .set(STROKE_DURATION, duration)
                .set(END_TO_END_DISTANCE, endToEnd)
                .set(TRAJECTORY_LENGTH, length)
                .set(END_TO_END_RATIO, endToEnd / length)
                .set(PAIRWISE_VELOCITY_20, percentile(velocity, 20))
                .set(PAIRWISE_VELOCITY_50, percentile(velocity, 50))
                .set(PAIRWISE_VELOCITY_80, percentile(velocity, 80))
                .set(PAIRWISE_ACCELERATION_20, percentile(acceleration, 20))
                .set(PAIRWISE_ACCELERATION_50, percentile(acceleration, 50))
                .set(PAIRWISE_ACCELERATION_80, percentile(acceleration, 80))
                .set(MEDIAN_VELOCITY_LAST_3, median(lastN(velocity, 3)))
                .set(MEDIAN_ACCELERATION_FIRST_5, median(firstN(acceleration, 5)))
                .set(LARGEST_DEVIATION, max(deviation))
                .set(DEVIATION_20, percentile(deviation, 20))
                .set(DEVIATION_50, percentile(deviation, 50))
                .set(DEVIATION_80, percentile(deviation, 80))
                .set(MEAN_RESULTANT_LENGTH, Math.hypot(sumCos, sumSin) / (n - 1))
                .set(INTER_STROKE_TIME, interStroke)
                .set(FINGER_ORIENTATION_CHANGE, last.orientation - first.orientation)
                .set(PHONE_ORIENTATION, phoneOrientation);

        // §2 step 2 / Req 3.4.2: reject rather than send a NaN or infinite value.
        FeatureName bad = f.firstInvalid();
        if (bad != null) {
            return ExtractionResult.rejected("non-finite feature value (" + bad.jsonName() + ")");
        }
        return ExtractionResult.accepted(f.build());
    }

    /** §2 step 1: keep a point only if its t is strictly greater than the last kept point's t. */
    static List<StrokePoint> clean(List<StrokePoint> points) {
        List<StrokePoint> kept = new ArrayList<>(points.size());
        for (StrokePoint p : points) {
            Objects.requireNonNull(p, "null point");
            if (kept.isEmpty() || p.t > kept.get(kept.size() - 1).t) {
                kept.add(p);
            }
        }
        return kept;
    }

    /** §3: v_i = d_i / dt_i, one value per segment (n-1 values). */
    static double[] velocities(double[] segLength, double[] segDt) {
        double[] v = new double[segLength.length];
        for (int i = 0; i < v.length; i++) {
            v[i] = segLength[i] / segDt[i];
        }
        return v;
    }

    /**
     * §3: a_j = (v_{j+1} - v_j) / ((dt_j + dt_{j+1}) / 2), the change in velocity over the time
     * between the two segment midpoints. Signed; n-2 values.
     */
    static double[] accelerations(double[] velocity, double[] segDt) {
        double[] a = new double[velocity.length - 1];
        for (int j = 0; j < a.length; j++) {
            a[j] = (velocity[j + 1] - velocity[j]) / ((segDt[j] + segDt[j + 1]) / 2);
        }
        return a;
    }

    /**
     * §3: perpendicular distance of each interior point (k = 1 .. n-2) from the end-to-end line,
     * dev_k = |Ex (y_k - y_0) - Ey (x_k - x_0)| / D.
     */
    static double[] deviations(List<StrokePoint> pts, double ex, double ey, double endToEnd) {
        StrokePoint first = pts.get(0);
        double[] dev = new double[pts.size() - 2];
        for (int k = 1; k <= dev.length; k++) {
            StrokePoint p = pts.get(k);
            dev[k - 1] = Math.abs(ex * (p.y - first.y) - ey * (p.x - first.x)) / endToEnd;
        }
        return dev;
    }

    /**
     * §3: percentile p (0-100) by linear interpolation between closest ranks, numpy's default.
     * Does not modify {@code values}.
     */
    static double percentile(double[] values, double p) {
        if (values.length == 0) {
            throw new IllegalArgumentException("percentile of no values");
        }
        double[] s = values.clone();
        Arrays.sort(s);
        double h = (s.length - 1) * p / 100.0;
        int lo = (int) Math.floor(h);
        int hi = Math.min(lo + 1, s.length - 1);
        return s[lo] + (h - lo) * (s[hi] - s[lo]);
    }

    /** The median is percentile 50 (§3). */
    static double median(double[] values) {
        return percentile(values, 50);
    }

    /** The last min(count, length) values (feature 21). */
    static double[] lastN(double[] values, int count) {
        return Arrays.copyOfRange(values, Math.max(0, values.length - count), values.length);
    }

    /** The first min(count, length) values (feature 22). */
    static double[] firstN(double[] values, int count) {
        return Arrays.copyOf(values, Math.min(count, values.length));
    }

    private static double sum(double[] values) {
        double total = 0;
        for (double v : values) {
            total += v;
        }
        return total;
    }

    private static double max(double[] values) {
        double m = values[0];
        for (double v : values) {
            m = Math.max(m, v);
        }
        return m;
    }
}
