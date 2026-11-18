package com.project.touchalytics.features;

/**
 * The 30 stroke features, in the canonical order of the REST contract
 * ({@code FeatureVector} in api/openapi.yaml, Req 3.4.5).
 *
 * <p>The declaration order is the wire order. Do not reorder or rename: the server, the database
 * columns and tests/test_android_feature_names.py all depend on it.
 */
public enum FeatureName {
    START_X("startX", true),
    START_Y("startY", true),
    STOP_X("stopX", true),
    STOP_Y("stopY", true),
    MID_STROKE_PRESSURE("midStrokePressure", true),
    MID_STROKE_AREA("midStrokeArea", true),
    MID_STROKE_FINGER_ORIENTATION("midStrokeFingerOrientation", false),
    DIRECTION_END_TO_END("directionEndToEnd", true),
    AVERAGE_DIRECTION("averageDirection", true),
    AVERAGE_VELOCITY("averageVelocity", true),
    STROKE_DURATION("strokeDuration", true),
    END_TO_END_DISTANCE("endToEndDistance", false),
    TRAJECTORY_LENGTH("trajectoryLength", false),
    END_TO_END_RATIO("endToEndRatio", false),
    PAIRWISE_VELOCITY_20("pairwiseVelocity20", false),
    PAIRWISE_VELOCITY_50("pairwiseVelocity50", true),
    PAIRWISE_VELOCITY_80("pairwiseVelocity80", false),
    PAIRWISE_ACCELERATION_20("pairwiseAcceleration20", false),
    PAIRWISE_ACCELERATION_50("pairwiseAcceleration50", false),
    PAIRWISE_ACCELERATION_80("pairwiseAcceleration80", false),
    MEDIAN_VELOCITY_LAST_3("medianVelocityLast3", false),
    MEDIAN_ACCELERATION_FIRST_5("medianAccelerationFirst5", false),
    LARGEST_DEVIATION("largestDeviation", false),
    DEVIATION_20("deviation20", false),
    DEVIATION_50("deviation50", false),
    DEVIATION_80("deviation80", false),
    MEAN_RESULTANT_LENGTH("meanResultantLength", false),
    INTER_STROKE_TIME("interStrokeTime", false),
    FINGER_ORIENTATION_CHANGE("fingerOrientationChange", false),
    PHONE_ORIENTATION("phoneOrientation", false);

    /** Number of features (30). */
    public static final int COUNT = values().length;

    private final String jsonName;
    private final boolean phase1;

    FeatureName(String jsonName, boolean phase1) {
        this.jsonName = jsonName;
        this.phase1 = phase1;
    }

    /** The property name used in the REST contract, e.g. {@code "startX"}. */
    public String jsonName() {
        return jsonName;
    }

    /** True for the 11 Phase 1 features kept as a subset for the baseline (Req 3.4.1.2). */
    public boolean isPhase1() {
        return phase1;
    }
}
