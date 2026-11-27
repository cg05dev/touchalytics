package com.project.touchalytics.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.project.touchalytics.session.AuthPolicy;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.features.FeatureName;
import com.project.touchalytics.features.FeatureVector;
import com.project.touchalytics.features.StrokePoint;

import java.util.List;

/**
 * Builds the contract's StrokeInput and FeatureVector JSON (api/openapi.yaml). Pure Java + Gson,
 * so StrokePayloadTest checks it on the JVM and tests/test_android_payload.py checks the same
 * fixture against the OpenAPI schema and the service's validator.
 */
public final class StrokePayload {
    public static final int DEVICE_MODEL_MAX = 64;

    private StrokePayload() {
    }

    /** The 30 features in FEATURE_ORDER; phoneOrientation as an integer, as the contract types it. */
    public static JsonObject features(FeatureVector features) {
        JsonObject out = new JsonObject();
        for (FeatureName name : FeatureName.values()) {
            double value = features.get(name);
            if (name == FeatureName.PHONE_ORIENTATION) {
                out.addProperty(name.jsonName(), (int) value);
            } else {
                out.addProperty(name.jsonName(), value);
            }
        }
        return out;
    }

    /** A StrokeInput body outside any session (tests and tools). */
    public static JsonObject strokeInput(CapturedStroke stroke, FeatureVector features,
                                         String clientStrokeId, String deviceModel) {
        return strokeInput(stroke, features, clientStrokeId, deviceModel, null, null);
    }

    /**
     * A StrokeInput body. Point {@code t} is milliseconds since the stroke's first point and
     * start/end times are UTC epoch milliseconds (docs/decisions.md D5).
     *
     * @param deviceModel {@code Build.MODEL}, or null to omit it (docs/decisions.md D6)
     * @param sessionTag the login session, or null to omit it (D13)
     * @param swiperLabel who is swiping in an evaluation session, or null in normal use (D13)
     */
    public static JsonObject strokeInput(CapturedStroke stroke, FeatureVector features,
                                         String clientStrokeId, String deviceModel,
                                         String sessionTag, String swiperLabel) {
        JsonObject body = new JsonObject();
        body.addProperty("clientStrokeId", clientStrokeId);
        body.addProperty("useCase", stroke.useCase());
        body.addProperty("startTime", stroke.startWallMs());
        body.addProperty("endTime", Math.max(stroke.endWallMs(), stroke.startWallMs()));
        if (deviceModel != null && !deviceModel.trim().isEmpty()) {
            String model = deviceModel.trim();
            body.addProperty("deviceModel",
                    model.length() > DEVICE_MODEL_MAX ? model.substring(0, DEVICE_MODEL_MAX) : model);
        }
        putIfPresent(body, "sessionTag", sessionTag);
        putIfPresent(body, "swiperLabel", swiperLabel);
        body.add("features", features(features));

        JsonArray points = new JsonArray();
        double t0 = stroke.firstT();
        for (StrokePoint p : stroke.points()) {
            JsonObject point = new JsonObject();
            point.addProperty("x", (float) p.x);
            point.addProperty("y", (float) p.y);
            point.addProperty("t", Math.max(0.0, p.t - t0));
            point.addProperty("pressure", (float) p.pressure);
            point.addProperty("size", (float) p.size);
            point.addProperty("orientation", (float) p.orientation);
            points.add(point);
        }
        body.add("points", points);
        return body;
    }

    /** POST /users/{userId}/locks body (D13): the lock and the strokes in its window. */
    public static JsonObject lockReport(String clientLockId, String sessionTag, AuthPolicy policy,
                                        long lockedAtMs, List<String> clientStrokeIds) {
        JsonObject body = new JsonObject();
        body.addProperty("clientLockId", clientLockId);
        body.addProperty("sessionTag", sessionTag);
        body.addProperty("k", policy.k);
        body.addProperty("n", policy.n);
        body.addProperty("lockedAt", lockedAtMs);
        JsonArray ids = new JsonArray();
        for (String id : clientStrokeIds) {
            ids.add(id);
        }
        body.add("clientStrokeIds", ids);
        return body;
    }

    private static void putIfPresent(JsonObject body, String key, String value) {
        if (value != null && !value.isEmpty()) {
            body.addProperty(key, value);
        }
    }
}
