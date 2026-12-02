package com.project.touchalytics.session;

/**
 * The session's mode and the status strip text (SDD 5.1, Req 4.4.6). Pure Java.
 *
 * <p>The mode comes from the server's count (Req 4.4.1.2): below {@code required} it is
 * enrollment, at or above it verification. A locked session (Req 8.4.3) is LOCKED whatever the
 * count. In verification the only ongoing indicator is the match counters (Req 8.4.6.2).
 */
public final class SessionStatus {

    public enum Mode { UNKNOWN, ENROLLMENT, VERIFICATION, LOCKED }

    public final Mode mode;
    public final int count;
    public final int required;
    public final int pending;
    public final int failed;
    public final int matches;
    public final int nonMatches;
    /** Non-null in an evaluation session: who is swiping now (SDD 9.1). */
    public final String swiperLabel;
    /** The current use case's share of enrollment (D14), or null when the server sent none. */
    public final UseCaseProgress progress;

    public SessionStatus(Integer count, Integer required, int pending, int failed, int matches, int nonMatches) {
        this(count, required, pending, failed, matches, nonMatches, false, null);
    }

    public SessionStatus(Integer count, Integer required, int pending, int failed, int matches, int nonMatches,
                         boolean locked, String swiperLabel) {
        this(count, required, pending, failed, matches, nonMatches, locked, swiperLabel, null);
    }

    public SessionStatus(Integer count, Integer required, int pending, int failed, int matches, int nonMatches,
                         boolean locked, String swiperLabel, UseCaseProgress progress) {
        this.progress = progress;
        this.mode = locked ? Mode.LOCKED
                : count == null || required == null ? Mode.UNKNOWN
                : count < required ? Mode.ENROLLMENT : Mode.VERIFICATION;
        this.count = count == null ? 0 : count;
        this.required = required == null ? 0 : required;
        this.pending = pending;
        this.failed = failed;
        this.matches = matches;
        this.nonMatches = nonMatches;
        this.swiperLabel = swiperLabel == null || swiperLabel.isEmpty() ? null : swiperLabel;
    }

    /** "Enrollment 47/50 · News 15/17 · Pending 1" or "Verification · Match 12 · No match 2 · Pending 0". */
    public String text() {
        StringBuilder s = new StringBuilder();
        switch (mode) {
            case ENROLLMENT:
                s.append("Enrollment ").append(count).append('/').append(required);
                if (progress != null) {
                    s.append(" · ").append(progress.text());  // D14: every use case counts
                }
                break;
            case VERIFICATION:
                s.append("Verification · Match ").append(matches).append(" · No match ").append(nonMatches);
                break;
            case LOCKED:
                return "Locked · log in again";
            default:
                s.append("Connecting…");
                break;
        }
        s.append(" · Pending ").append(pending);
        if (failed > 0) {
            s.append(" · Failed ").append(failed);  // Req 4.4.6.4: never a silent failure
        }
        if (swiperLabel != null) {
            s.append(" · Eval: ").append(swiperLabel);  // lock is off while evaluating
        }
        return s.toString();
    }
}
