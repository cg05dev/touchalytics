package com.project.touchalytics.features;

import java.util.Arrays;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * The 30 feature values of one accepted stroke. Immutable; every value is finite.
 *
 * <p>Build one with {@link Builder}, which refuses to build until all 30 features are set, so a
 * partial vector can never be produced (Req 3.4.2).
 */
public final class FeatureVector {

    private final double[] values;

    private FeatureVector(double[] values) {
        this.values = values;
    }

    /** The value of one feature. */
    public double get(FeatureName name) {
        return values[name.ordinal()];
    }

    /** All 30 values in contract order (a copy). */
    public double[] toArray() {
        return values.clone();
    }

    /**
     * The values keyed by contract name, in contract order. Serialized as the {@code features}
     * object of a {@code StrokeInput} request body.
     */
    public Map<String, Double> toMap() {
        Map<String, Double> map = new LinkedHashMap<>();
        for (FeatureName name : FeatureName.values()) {
            map.put(name.jsonName(), values[name.ordinal()]);
        }
        return Collections.unmodifiableMap(map);
    }

    @Override
    public boolean equals(Object o) {
        return o instanceof FeatureVector && Arrays.equals(values, ((FeatureVector) o).values);
    }

    @Override
    public int hashCode() {
        return Arrays.hashCode(values);
    }

    @Override
    public String toString() {
        return "FeatureVector" + toMap();
    }

    /** Collects the 30 values; {@link #build()} fails if any is missing or not finite. */
    public static final class Builder {

        private final double[] values = new double[FeatureName.COUNT];
        private final boolean[] isSet = new boolean[FeatureName.COUNT];

        public Builder set(FeatureName name, double value) {
            values[name.ordinal()] = value;
            isSet[name.ordinal()] = true;
            return this;
        }

        /** The first feature that is unset or not finite, or {@code null} if there is none. */
        public FeatureName firstInvalid() {
            for (FeatureName name : FeatureName.values()) {
                int i = name.ordinal();
                if (!isSet[i] || !Double.isFinite(values[i])) {
                    return name;
                }
            }
            return null;
        }

        /**
         * @throws IllegalStateException if a feature is unset or not finite. The extractor checks
         *     {@link #firstInvalid()} first and rejects the stroke instead, so this only fires on a
         *     programming error.
         */
        public FeatureVector build() {
            FeatureName bad = firstInvalid();
            if (bad != null) {
                throw new IllegalStateException("feature " + bad.jsonName() + " is unset or not finite");
            }
            return new FeatureVector(values.clone());
        }
    }
}
