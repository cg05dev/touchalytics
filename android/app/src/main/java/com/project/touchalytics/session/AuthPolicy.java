package com.project.touchalytics.session;

/**
 * The lock rule (Req 8.2.3, 8.4.4): lock when {@code k} of the last {@code n} results are
 * mismatches. It lives only on the device, so changing it never retrains the classifier.
 */
public final class AuthPolicy {
    public static final int DEFAULT_K = 5;
    public static final int DEFAULT_N = 8;
    public static final int MAX_N = 50;

    public final int k;
    public final int n;

    public AuthPolicy(int k, int n) {
        String error = validate(k, n);
        if (error != null) {
            throw new IllegalArgumentException(error);
        }
        this.k = k;
        this.n = n;
    }

    public static AuthPolicy defaults() {
        return new AuthPolicy(DEFAULT_K, DEFAULT_N);
    }

    /** Why (k, n) is not a usable policy, or null if it is. */
    public static String validate(int k, int n) {
        if (n < 1 || n > MAX_N) {
            return "N must be between 1 and " + MAX_N;
        }
        if (k < 1 || k > n) {
            return "K must be between 1 and N";
        }
        return null;
    }

    @Override
    public boolean equals(Object o) {
        return o instanceof AuthPolicy && ((AuthPolicy) o).k == k && ((AuthPolicy) o).n == n;
    }

    @Override
    public int hashCode() {
        return 31 * k + n;
    }

    @Override
    public String toString() {
        return k + " of " + n;
    }
}
