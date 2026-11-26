package com.project.touchalytics.queue;

/** What the upload worker does with a queued stroke after the service answers (SDD 5.1). */
public enum UploadOutcome {
    /** 201 stored, or 200 already stored (same clientStrokeId): delete the row. */
    STORED,
    /** The service rejected this stroke (4xx): mark it failed and move on, so it cannot block the queue. */
    REJECTED,
    /** Server error or unreachable: keep it and retry later, in order (Req 4.4.4.1). */
    RETRY;

    public static UploadOutcome forStatus(int status) {
        if (status == 200 || status == 201) {
            return STORED;
        }
        if (status == 408 || status == 429) {
            return RETRY;  // timeouts and throttling are not about the stroke
        }
        if (status >= 400 && status < 500) {
            return REJECTED;
        }
        return RETRY;
    }
}
