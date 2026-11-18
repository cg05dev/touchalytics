package com.project.touchalytics.features;

import java.util.Objects;

/**
 * The outcome of extracting one stroke: either 30 features, or the reason the stroke was rejected
 * (Req 3.4.2). A rejected stroke is not queued, uploaded or counted.
 */
public final class ExtractionResult {

    private final FeatureVector features;
    private final String rejectionReason;

    private ExtractionResult(FeatureVector features, String rejectionReason) {
        this.features = features;
        this.rejectionReason = rejectionReason;
    }

    static ExtractionResult accepted(FeatureVector features) {
        return new ExtractionResult(Objects.requireNonNull(features), null);
    }

    static ExtractionResult rejected(String reason) {
        return new ExtractionResult(null, Objects.requireNonNull(reason));
    }

    public boolean isAccepted() {
        return features != null;
    }

    /** @throws IllegalStateException if the stroke was rejected. */
    public FeatureVector features() {
        if (features == null) {
            throw new IllegalStateException("stroke was rejected: " + rejectionReason);
        }
        return features;
    }

    /** Why the stroke was rejected, or {@code null} if it was accepted. */
    public String rejectionReason() {
        return rejectionReason;
    }

    @Override
    public String toString() {
        return isAccepted() ? "Accepted" : "Rejected(" + rejectionReason + ")";
    }
}
