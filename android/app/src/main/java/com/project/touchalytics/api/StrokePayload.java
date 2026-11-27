package com.project.touchalytics.api;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.features.FeatureName;
import com.project.touchalytics.features.FeatureVector;
import com.project.touchalytics.features.StrokePoint;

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

    /**
     * A StrokeInput body. Point {@code t} is milliseconds since the stroke's first point and
     * start/end times are UTC epoch milliseconds (docs/decisions.md D5).
     *
     * @param deviceModel {@code Build.MODEL}, or null to omit it (docs/decisions.md D6)
     */
    public static JsonObject strokeInput(CapturedStroke stroke, FeatureVector features,
                                         String clientStrokeId, String deviceModel) {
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
}
