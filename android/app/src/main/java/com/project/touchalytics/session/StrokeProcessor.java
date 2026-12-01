package com.project.touchalytics.session;

import com.google.gson.JsonObject;
import com.project.touchalytics.api.StrokePayload;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.features.ExtractionResult;
import com.project.touchalytics.features.StrokeFeatureExtractor;

import java.util.OptionalDouble;

/**
 * Turns a captured stroke into an upload (SDD 5.1 "stroke flow"): extract the features, and
 * either drop the stroke (Req 4.4.2.1, 3.4.2) or build its StrokeInput.
 *
 * <p>It remembers the end time of the previous accepted stroke of this login session, which
 * feature 28 (interStrokeTime) needs. A rejected stroke does not move it. Pure Java; call it
 * from one thread.
 */
public final class StrokeProcessor {

    /** The result for one stroke. */
    public static final class Outcome {
        public final boolean accepted;
        public final String rejectionReason;  // when rejected
        public final String clientStrokeId;   // when accepted
        public final JsonObject strokeInput;  // when accepted
        public final JsonObject features;     // when accepted: the same 30 values, for /authenticate

        private Outcome(boolean accepted, String reason, String id, JsonObject input, JsonObject features) {
            this.accepted = accepted;
            this.rejectionReason = reason;
            this.clientStrokeId = id;
            this.strokeInput = input;
            this.features = features;
        }
    }

    private OptionalDouble previousEndT;

    /** @param previousEndT restored after process death, or empty at login */
    public StrokeProcessor(OptionalDouble previousEndT) {
        this.previousEndT = previousEndT;
    }

    public OptionalDouble previousEndT() {
        return previousEndT;
    }

    public Outcome process(CapturedStroke stroke, String clientStrokeId, String deviceModel) {
        return process(stroke, clientStrokeId, deviceModel, null, null, null);
    }

    /** The last three go into the upload (D13); each may be null. */
    public Outcome process(CapturedStroke stroke, String clientStrokeId, String deviceModel,
                           String sessionTag, String swiperLabel, String captureMode) {
        ExtractionResult result = StrokeFeatureExtractor.extract(stroke.points(), previousEndT, stroke.rotation());
        if (!result.isAccepted()) {
            return new Outcome(false, result.rejectionReason(), null, null, null);
        }
        previousEndT = OptionalDouble.of(stroke.lastT());
        JsonObject input = StrokePayload.strokeInput(stroke, result.features(), clientStrokeId, deviceModel,
                sessionTag, swiperLabel, captureMode);
        return new Outcome(true, null, clientStrokeId, input, input.getAsJsonObject("features"));
    }
}
