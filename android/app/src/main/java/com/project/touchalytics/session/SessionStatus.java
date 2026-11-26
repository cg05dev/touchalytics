package com.project.touchalytics.session;

/**
 * The session's mode and the status strip text (SDD 5.1, Req 4.4.6). Pure Java.
 *
 * <p>The mode comes only from the server's count (Req 4.4.1.2): below {@code required} it is
 * enrollment, at or above it verification. Locking (Section 8) is added with the
 * authentication window.
 */
public final class SessionStatus {

    public enum Mode { UNKNOWN, ENROLLMENT, VERIFICATION }

    public final Mode mode;
    public final int count;
    public final int required;
    public final int pending;
    public final int failed;
    public final int matches;
    public final int nonMatches;

    public SessionStatus(Integer count, Integer required, int pending, int failed, int matches, int nonMatches) {
        this.mode = count == null || required == null ? Mode.UNKNOWN
                : count < required ? Mode.ENROLLMENT : Mode.VERIFICATION;
        this.count = count == null ? 0 : count;
        this.required = required == null ? 0 : required;
        this.pending = pending;
        this.failed = failed;
        this.matches = matches;
        this.nonMatches = nonMatches;
    }

    /** "Enrollment 47/50 · Pending 1" or "Verification · Match 12 · No match 2 · Pending 0". */
    public String text() {
        StringBuilder s = new StringBuilder();
        switch (mode) {
            case ENROLLMENT:
                s.append("Enrollment ").append(count).append('/').append(required);
                break;
            case VERIFICATION:
                s.append("Verification · Match ").append(matches).append(" · No match ").append(nonMatches);
                break;
            default:
                s.append("Connecting…");
                break;
        }
        s.append(" · Pending ").append(pending);
        if (failed > 0) {
            s.append(" · Failed ").append(failed);  // Req 4.4.6.4: never a silent failure
        }
        return s.toString();
    }
}
