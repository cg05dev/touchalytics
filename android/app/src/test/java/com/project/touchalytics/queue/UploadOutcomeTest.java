package com.project.touchalytics.queue;

import static com.project.touchalytics.queue.UploadOutcome.REJECTED;
import static com.project.touchalytics.queue.UploadOutcome.RETRY;
import static com.project.touchalytics.queue.UploadOutcome.STORED;
import static org.junit.Assert.assertEquals;

import org.junit.Test;

/** The queue removes a stroke only once the service has stored it (Req 4.4.4.2, TC-SC-06). */
public class UploadOutcomeTest {
    @Test
    public void createdAndAlreadyStoredBothDeleteTheRow() {
        assertEquals(STORED, UploadOutcome.forStatus(201));
        assertEquals(STORED, UploadOutcome.forStatus(200));
    }

    @Test
    public void serverErrorsAndThrottlingAreRetried() {
        for (int status : new int[]{500, 502, 503, 504, 408, 429}) {
            assertEquals(String.valueOf(status), RETRY, UploadOutcome.forStatus(status));
        }
    }

    @Test
    public void aRejectedStrokeIsMarkedFailedSoItCannotBlockTheQueue() {
        for (int status : new int[]{400, 404, 409, 413}) {
            assertEquals(String.valueOf(status), REJECTED, UploadOutcome.forStatus(status));
        }
    }

    @Test
    public void unexpectedSuccessCodesAreNotTakenAsStored() {
        assertEquals(RETRY, UploadOutcome.forStatus(204));
        assertEquals(RETRY, UploadOutcome.forStatus(302));
    }
}
