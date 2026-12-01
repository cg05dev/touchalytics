package com.project.touchalytics.api;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import com.google.gson.GsonBuilder;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.capture.StrokeRecorder;
import com.project.touchalytics.features.ExtractionResult;
import com.project.touchalytics.features.FeatureName;
import com.project.touchalytics.features.StrokeFeatureExtractor;
import com.project.touchalytics.features.StrokePoint;
import com.project.touchalytics.session.AuthPolicy;

import org.junit.Test;

import java.io.File;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.OptionalDouble;

/**
 * The upload bodies match api/openapi.yaml (TC-INT-02). The golden file is also validated by
 * tests/test_android_payload.py against the OpenAPI schema and the service's own validator.
 */
public class StrokePayloadTest {
    static final String ID = "3f2b8c1e-5d4a-4e6b-9c7d-1a2b3c4d5e6f";
    static final long OFFSET = 1_767_225_600_000L - 250_000;  // event time 250000 ms = 2026-01-01T00:00Z

    /** A gentle upward swipe of 9 samples, 8 ms apart, captured in landscape (rotation 1). */
    static CapturedStroke sampleStroke() {
        StrokeRecorder r = new StrokeRecorder();
        double t0 = 250_000.0;
        for (int i = 0; i < 9; i++) {
            StrokePoint p = new StrokePoint(540 - 3.5 * i, 1500 - 60.0 * i - 2.0 * i * i, t0 + 8 * i,
                    0.55 + 0.01 * i, 0.12, 0.25);
            if (i == 0) {
                r.down(p, "image-comparison", 1, OFFSET);
            } else if (i < 8) {
                r.move(p);
            } else {
                return r.up(p);
            }
        }
        throw new AssertionError();
    }

    static ExtractionResult extract(CapturedStroke s) {
        ExtractionResult result = StrokeFeatureExtractor.extract(s.points(), OptionalDouble.empty(), s.rotation());
        assertTrue(String.valueOf(result), result.isAccepted());
        return result;
    }

    private static JsonObject sampleInput(String deviceModel) {
        CapturedStroke s = sampleStroke();
        return StrokePayload.strokeInput(s, extract(s).features(), ID, deviceModel);
    }

    @Test
    public void hasTheContractFields() {
        JsonObject body = sampleInput("Pixel 8");
        assertEquals(ID, body.get("clientStrokeId").getAsString());
        assertEquals("image-comparison", body.get("useCase").getAsString());
        assertEquals(1_767_225_600_000L, body.get("startTime").getAsLong());
        assertEquals(1_767_225_600_064L, body.get("endTime").getAsLong());
        assertEquals("Pixel 8", body.get("deviceModel").getAsString());
        assertEquals(FeatureName.COUNT, body.getAsJsonObject("features").size());
    }

    @Test
    public void pointTimesAreRelativeToTheFirstPoint() {
        JsonArray points = sampleInput(null).getAsJsonArray("points");
        assertEquals(9, points.size());
        for (int i = 0; i < points.size(); i++) {
            JsonObject p = points.get(i).getAsJsonObject();
            assertEquals(8.0 * i, p.get("t").getAsDouble(), 0);
            assertEquals(6, p.size());
        }
    }

    @Test
    public void featuresAreInContractOrderAndPhoneOrientationIsAnInteger() {
        JsonObject features = sampleInput(null).getAsJsonObject("features");
        int i = 0;
        for (String key : features.keySet()) {
            assertEquals(FeatureName.values()[i++].jsonName(), key);
        }
        assertEquals("1", features.get("phoneOrientation").toString());
    }

    @Test
    public void deviceModelIsOmittedWhenBlankAndCutTo64() {
        assertFalse(sampleInput(null).has("deviceModel"));
        assertFalse(sampleInput("   ").has("deviceModel"));
        String longModel = new String(new char[80]).replace('\0', 'm');
        assertEquals(64, sampleInput(longModel).get("deviceModel").getAsString().length());
    }

    @Test
    public void authenticationRequestCarriesTheSameFeatures() {
        JsonObject input = sampleInput(null);
        JsonObject auth = ApiModels.authenticationRequest(input.getAsJsonObject("features"), ID, "tag", 3);
        assertEquals(input.get("features"), auth.get("features"));
        assertEquals(3, auth.get("clientSequence").getAsLong());
    }

    private static final String TAG = "0b6e2f9a-1c3d-4e5f-8a7b-6c5d4e3f2a1b";

    @Test
    public void sessionFieldsAreSentOnlyWhenPresent() {
        CapturedStroke s = sampleStroke();
        JsonObject both = StrokePayload.strokeInput(s, extract(s).features(), ID, null, TAG, "amy", StrokePayload.VERIFICATION);
        assertEquals(TAG, both.get("sessionTag").getAsString());
        assertEquals("amy", both.get("swiperLabel").getAsString());
        assertEquals("verification", both.get("captureMode").getAsString());
        JsonObject none = StrokePayload.strokeInput(s, extract(s).features(), ID, null, TAG, "", null);
        assertFalse(none.has("swiperLabel"));  // the contract has no empty label
        assertFalse(none.has("captureMode"));
        assertFalse(sampleInput(null).has("sessionTag"));
    }

    @Test
    public void lockReportNamesTheSessionAndPolicy() {
        JsonObject body = StrokePayload.lockReport("c1", TAG, new AuthPolicy(3, 5), 42L);
        assertEquals(3, body.get("k").getAsInt());
        assertEquals(5, body.get("n").getAsInt());
        assertEquals(42L, body.get("lockedAt").getAsLong());
        assertEquals(TAG, body.get("sessionTag").getAsString());
    }

    @Test
    public void matchesTheGoldenFileTheServiceValidates() throws Exception {
        JsonObject actual = new JsonObject();
        JsonObject input = sampleInput("Pixel 8");
        actual.add("strokeInput", input);
        actual.add("authenticationRequest", ApiModels.authenticationRequest(
                input.getAsJsonObject("features"), ID, TAG, 0));
        CapturedStroke s = sampleStroke();
        actual.add("sessionStrokeInput", StrokePayload.strokeInput(s, extract(s).features(), ID, "Pixel 8", TAG, "amy", StrokePayload.VERIFICATION));
        actual.add("lockReport", StrokePayload.lockReport("5f0c7a2e-8b1d-4c3e-9f6a-2d4b8e1c7a90", TAG,
                new AuthPolicy(5, 8), 1764201600000L));

        JsonElement expected;
        try (InputStream in = getClass().getClassLoader().getResourceAsStream("stroke-input-golden.json")) {
            if (in == null) {
                expected = null;
            } else {
                expected = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            }
        }
        // Compare the bytes the service would receive: parse what Gson writes, so a float
        // 0.55f and the parsed 0.55 compare equal, as they do on the wire.
        if (!JsonParser.parseString(actual.toString()).equals(expected)) {
            File out = new File("build/stroke-input-golden.json");
            Files.write(out.toPath(), (new GsonBuilder().setPrettyPrinting().create().toJson(actual) + "\n")
                    .getBytes(StandardCharsets.UTF_8));
            fail("payload changed: review " + out.getAbsolutePath()
                    + ", copy it to app/src/test/resources/, then run pytest tests/test_android_payload.py");
        }
        assertNotNull(expected);
    }
}
