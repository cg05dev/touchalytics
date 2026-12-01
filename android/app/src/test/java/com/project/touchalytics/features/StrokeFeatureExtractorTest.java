package com.project.touchalytics.features;

import static com.project.touchalytics.features.FeatureName.*;
import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

import org.junit.Test;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.OptionalDouble;

/**
 * Test cases TC-FX-01, TC-FX-03, TC-FX-04, TC-FX-05 and TC-FX-06 of the test case specification.
 * Expected values come from docs/feature-definitions.md and tests/reference_features.py.
 */
public class StrokeFeatureExtractorTest {

    private static final double REL = 1e-9;
    private static final double ABS = 1e-12;

    // ---------------------------------------------------------------- helpers

    private static StrokePoint p(double x, double y, double t) {
        return new StrokePoint(x, y, t, 1.0, 0.1, 0.0);
    }

    /** The worked example of feature-definitions.md §5 (fixture F1). */
    private static List<StrokePoint> workedExample() {
        return Arrays.asList(
                new StrokePoint(100, 200, 1000, 0.50, 0.10, 0.0),
                new StrokePoint(130, 240, 1010, 0.60, 0.12, 0.1),
                new StrokePoint(130, 240, 1010, 0.99, 0.99, 0.9),  // repeated timestamp: dropped
                new StrokePoint(190, 300, 1020, 0.70, 0.14, 0.2),
                new StrokePoint(250, 400, 1040, 0.65, 0.13, 0.3));
    }

    private static FeatureVector accepted(ExtractionResult r) {
        assertTrue("expected accepted, got " + r, r.isAccepted());
        return r.features();
    }

    private static void assertClose(String what, double expected, double actual) {
        double tol = Math.max(ABS, REL * Math.abs(expected));
        assertEquals(what, expected, actual, tol);
    }

    private static void assertRejected(ExtractionResult r, String reasonStart) {
        assertFalse("expected rejection, got " + r, r.isAccepted());
        assertTrue(r.rejectionReason(), r.rejectionReason().startsWith(reasonStart));
    }

    // ---------------------------------------------------------------- TC-FX-01: worked example

    @Test
    public void workedExampleMatchesTheDefinitionsDocument() {
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0));
        Object[][] expected = {
                {START_X, 100.0}, {START_Y, 200.0}, {STOP_X, 250.0}, {STOP_Y, 400.0},
                {MID_STROKE_PRESSURE, 0.7}, {MID_STROKE_AREA, 0.14}, {MID_STROKE_FINGER_ORIENTATION, 0.2},
                {DIRECTION_END_TO_END, 0.9272952180}, {AVERAGE_DIRECTION, 0.9143891222},
                {AVERAGE_VELOCITY, 6.286796291}, {STROKE_DURATION, 40.0}, {END_TO_END_DISTANCE, 250.0},
                {TRAJECTORY_LENGTH, 251.4718516}, {END_TO_END_RATIO, 0.9941470521},
                {PAIRWISE_VELOCITY_20, 5.332380758}, {PAIRWISE_VELOCITY_50, 5.830951895},
                {PAIRWISE_VELOCITY_80, 7.423549582}, {PAIRWISE_ACCELERATION_20, -0.07185861142},
                {PAIRWISE_ACCELERATION_50, 0.0857864194}, {PAIRWISE_ACCELERATION_80, 0.2434314502},
                {MEDIAN_VELOCITY_LAST_3, 5.830951895}, {MEDIAN_ACCELERATION_FIRST_5, 0.0857864194},
                {LARGEST_DEVIATION, 12.0}, {DEVIATION_20, 2.4}, {DEVIATION_50, 6.0}, {DEVIATION_80, 9.6},
                {MEAN_RESULTANT_LENGTH, 0.9949632922}, {INTER_STROKE_TIME, 400.0},
                {FINGER_ORIENTATION_CHANGE, 0.3}, {PHONE_ORIENTATION, 0.0},
        };
        assertEquals("the test must check all 30 features", FeatureName.COUNT, expected.length);
        for (Object[] e : expected) {
            FeatureName name = (FeatureName) e[0];
            // The document gives 10 significant digits, so compare to 1e-9 relative.
            double want = (Double) e[1];
            assertEquals(name.jsonName(), want, f.get(name), Math.max(1e-12, 1e-9 * Math.abs(want)));
        }
    }

    @Test
    public void repeatedTimestampIsDroppedSoTheMidPointIsRawSampleThree() {
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0));
        assertEquals(0.70, f.get(MID_STROKE_PRESSURE), 0.0);  // raw sample 3, not the dropped 0.99
    }

    @Test
    public void featuresAreInContractOrder() {
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0));
        List<String> keys = new ArrayList<>(f.toMap().keySet());
        assertEquals(FeatureName.COUNT, keys.size());
        for (FeatureName name : FeatureName.values()) {
            assertEquals(name.jsonName(), keys.get(name.ordinal()));
        }
        assertEquals(30, FeatureName.COUNT);
    }

    // ---------------------------------------------------------------- TC-FX-03: rejection

    @Test
    public void threePointsAreRejected() {
        assertRejected(StrokeFeatureExtractor.extract(
                Arrays.asList(p(0, 0, 0), p(10, 0, 10), p(20, 0, 20)), OptionalDouble.empty(), 0), "fewer than 4");
    }

    @Test
    public void fiveRawPointsWithTwoRepeatsLeaveThreeAndAreRejected() {
        List<StrokePoint> pts = Arrays.asList(p(0, 0, 0), p(5, 0, 0), p(10, 0, 10), p(15, 0, 10), p(20, 0, 20));
        assertRejected(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 0), "fewer than 4 points after cleaning (3)");
    }

    @Test
    public void closedLoopIsRejected() {
        List<StrokePoint> pts = Arrays.asList(p(0, 0, 0), p(10, 0, 10), p(10, 10, 20), p(0, 0, 30));
        assertRejected(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 0), "zero-length end-to-end");
    }

    @Test
    public void nanPressureAtTheMidPointIsRejected() {
        List<StrokePoint> pts = Arrays.asList(p(0, 0, 0), p(10, 0, 10),
                new StrokePoint(20, 0, 20, Double.NaN, 0.1, 0), p(30, 0, 30));
        assertRejected(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 0),
                "non-finite feature value (midStrokePressure)");
    }

    @Test
    public void strokeStartingBeforeThePreviousEndedIsRejected() {
        assertRejected(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(1001), 0),
                "stroke starts before");
    }

    @Test(expected = IllegalStateException.class)
    public void aRejectedResultHasNoFeatures() {
        StrokeFeatureExtractor.extract(Arrays.asList(p(0, 0, 0)), OptionalDouble.empty(), 0).features();
    }

    @Test(expected = IllegalStateException.class)
    public void builderRefusesAPartialVector() {
        new FeatureVector.Builder().set(START_X, 1).build();
    }

    @Test(expected = IllegalArgumentException.class)
    public void invalidPhoneOrientationIsAProgrammingError() {
        StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.empty(), 4);
    }

    // ---------------------------------------------------------------- TC-FX-04: boundaries

    @Test
    public void straightLineHasZeroDeviationAndUnitRatios() {
        List<StrokePoint> pts = new ArrayList<>();
        for (int i = 0; i < 6; i++) {
            pts.add(p(3 * i, 4 * i, 10 * i));
        }
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 1));
        assertEquals(0.0, f.get(LARGEST_DEVIATION), 1e-12);
        assertEquals(1.0, f.get(MEAN_RESULTANT_LENGTH), 1e-12);
        assertEquals(1.0, f.get(END_TO_END_RATIO), 1e-12);
        assertEquals(1.0, f.get(PHONE_ORIENTATION), 0.0);
    }

    @Test
    public void averageDirectionIsCircularNotArithmetic() {
        // Segments alternate just above and just below the negative x axis (about +pi and -pi).
        // An arithmetic mean would give about 0, the opposite direction.
        List<StrokePoint> pts = Arrays.asList(p(0, 0, 0), p(-10, 0.1, 10), p(-20, 0, 20), p(-30, 0.1, 30),
                p(-40, 0, 40));
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 0));
        assertEquals(Math.PI, Math.abs(f.get(AVERAGE_DIRECTION)), 0.01);
    }

    @Test
    public void constantEmulatorPressureIsAccepted() {
        List<StrokePoint> pts = Arrays.asList(p(0, 0, 0), p(10, 5, 10), p(20, 5, 20), p(30, 0, 30));
        assertEquals(1.0, accepted(StrokeFeatureExtractor.extract(pts, OptionalDouble.empty(), 0))
                .get(MID_STROKE_PRESSURE), 0.0);
    }

    @Test
    public void firstStrokeOfASessionHasZeroInterStrokeTime() {
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.empty(), 0));
        assertEquals(0.0, f.get(INTER_STROKE_TIME), 0.0);
    }

    @Test
    public void phoneOrientationIsTheRotation() {  // (e): F1 with rotation 1
        FeatureVector f = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 1));
        assertEquals(1.0, f.get(PHONE_ORIENTATION), 0.0);
    }

    @Test
    public void percentileInterpolatesLinearlyAndDoesNotModifyItsInput() {
        double[] v = {4, 1, 3, 2};
        assertEquals(1.6, StrokeFeatureExtractor.percentile(v, 20), 1e-12);
        assertEquals(3.4, StrokeFeatureExtractor.percentile(v, 80), 1e-12);
        assertEquals(2.5, StrokeFeatureExtractor.percentile(v, 50), 1e-12);
        assertEquals(7.0, StrokeFeatureExtractor.percentile(new double[]{7}, 80), 0.0);
        assertArrayEquals(new double[]{4, 1, 3, 2}, v, 0.0);
    }

    // ---------------------------------------------------------------- TC-FX-05: one extractor for all use cases (see StrokeProcessorTest)

    @Test
    public void extractionIsDeterministicAndIndependentOfCaller() {
        // The extractor sees only points, so the same points give the same vector whichever use
        // case delivered them.
        FeatureVector a = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0));
        FeatureVector b = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0));
        assertEquals(a, b);
    }

    // ---------------------------------------------------------------- TC-FX-06: agrees with the reference

    @Test
    public void agreesWithTheReferenceImplementationOnGeneratedStrokes() throws Exception {
        JsonObject root;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("extractor-reference.json")) {
            assertNotNull("run tests/generate_extractor_fixture.py", in);
            root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
        }
        JsonArray order = root.getAsJsonArray("featureOrder");
        for (FeatureName name : FeatureName.values()) {
            assertEquals("fixture feature order", order.get(name.ordinal()).getAsString(), name.jsonName());
        }

        int checked = 0;
        int rejected = 0;
        JsonArray strokes = root.getAsJsonArray("strokes");
        for (int i = 0; i < strokes.size(); i++) {
            JsonObject s = strokes.get(i).getAsJsonObject();
            List<StrokePoint> pts = new ArrayList<>();
            for (JsonElement e : s.getAsJsonArray("points")) {
                JsonArray a = e.getAsJsonArray();
                pts.add(new StrokePoint(a.get(0).getAsDouble(), a.get(1).getAsDouble(), a.get(2).getAsDouble(),
                        a.get(3).getAsDouble(), a.get(4).getAsDouble(), a.get(5).getAsDouble()));
            }
            JsonElement prev = s.get("previousStrokeEndT");
            OptionalDouble previous = prev.isJsonNull() ? OptionalDouble.empty() : OptionalDouble.of(prev.getAsDouble());
            ExtractionResult r = StrokeFeatureExtractor.extract(pts, previous, s.get("phoneOrientation").getAsInt());

            if (s.get("rejected").isJsonNull()) {
                if (!r.isAccepted()) {
                    fail("stroke " + i + ": reference accepts, extractor rejects: " + r.rejectionReason());
                }
                JsonArray want = s.getAsJsonArray("features");
                double[] got = r.features().toArray();
                for (int k = 0; k < FeatureName.COUNT; k++) {
                    assertClose("stroke " + i + " " + FeatureName.values()[k].jsonName(), want.get(k).getAsDouble(), got[k]);
                }
            } else {
                rejected++;
                String reason = s.get("rejected").getAsString();
                assertFalse("stroke " + i + ": reference rejects (" + reason + "), extractor accepts", r.isAccepted());
                assertTrue("stroke " + i + ": reason " + r.rejectionReason() + " vs " + reason,
                        r.rejectionReason().startsWith(reason));
            }
            checked++;
        }
        assertEquals(1000, checked);
        assertTrue("fixture should include rejected strokes", rejected > 0);
    }

    @Test
    public void toMapIsUnmodifiable() {
        Map<String, Double> m = accepted(StrokeFeatureExtractor.extract(workedExample(), OptionalDouble.of(600), 0)).toMap();
        try {
            m.put("startX", 0.0);
            fail("toMap() must be unmodifiable");
        } catch (UnsupportedOperationException expected) {
            // ok
        }
    }
}
