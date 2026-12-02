package com.project.touchalytics.queue;

import android.content.Context;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.work.BackoffPolicy;
import androidx.work.Constraints;
import androidx.work.ExistingWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.OneTimeWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import com.project.touchalytics.api.ApiClient;
import com.project.touchalytics.api.ApiModels;
import com.project.touchalytics.api.TouchalyticsApi;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

import okhttp3.ResponseBody;
import retrofit2.Response;

/**
 * Drains the stroke queue oldest-first (SDD 5.1, Req 4.4.4).
 *
 * <ul>
 *   <li>201 or 200: delete the row, then re-read the user's count (Req 4.4.3).</li>
 *   <li>Other 4xx: mark the row failed, so it shows as failed and cannot block the queue.</li>
 *   <li>Network error or 5xx: stop and let WorkManager retry with backoff, keeping the order.</li>
 * </ul>
 */
public class UploadWorker extends Worker {
    private static final String TAG = "UploadWorker";
    private static final String WORK_NAME = "stroke-upload";

    public UploadWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    /** Make sure a pass runs after the row just queued, even if one is already running. */
    public static void schedule(Context context) {
        OneTimeWorkRequest request = new OneTimeWorkRequest.Builder(UploadWorker.class)
                .setConstraints(new Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build();
        WorkManager.getInstance(context)
                .enqueueUniqueWork(WORK_NAME, ExistingWorkPolicy.APPEND_OR_REPLACE, request);
    }

    @NonNull
    @Override
    public Result doWork() {
        StrokeQueueDao dao = AppDatabase.get(getApplicationContext()).queue();
        TouchalyticsApi api = ApiClient.api();
        QueuedStroke next;
        while ((next = dao.oldestPending()) != null) {
            if (isStopped()) {
                return Result.retry();
            }
            Response<ResponseBody> response;
            try {
                response = (next.kind == QueuedStroke.KIND_LOCK
                        ? api.reportLock(next.userId, ApiClient.json(next.payload))
                        : api.insertStroke(next.userId, ApiClient.json(next.payload))).execute();
            } catch (IOException e) {
                Log.i(TAG, "service unreachable; will retry: " + e.getMessage());
                return Result.retry();
            }
            int status = response.code();
            switch (UploadOutcome.forStatus(status)) {
                case STORED:
                    closeQuietly(response.body());
                    dao.delete(next.seq);
                    refreshCount(dao, api, next.userId);  // a lock can lower it (D13)
                    break;
                case REJECTED:
                    String why = ApiModels.ApiError.describe(status, response.errorBody());
                    Log.w(TAG, (next.kind == QueuedStroke.KIND_LOCK ? "lock " : "stroke ")
                            + next.clientStrokeId + " rejected: " + why);
                    dao.markFailed(next.seq, why);
                    break;
                case RETRY:
                default:
                    closeQuietly(response.errorBody());
                    Log.i(TAG, "service answered " + status + "; will retry");
                    return Result.retry();
            }
        }
        return Result.success();
    }

    /** Re-read the stored count, so the mode switches without a restart (Req 4.4.3.2). */
    static void refreshCount(StrokeQueueDao dao, TouchalyticsApi api, int userId) {
        try {
            Response<ApiModels.StrokeCount> r = api.strokeCount(userId).execute();
            ApiModels.StrokeCount body = r.body();
            if (r.isSuccessful() && body != null) {
                dao.saveCount(new ServerCount(userId, body.count, body.required, System.currentTimeMillis()));
            }
        } catch (IOException e) {
            Log.i(TAG, "count refresh failed: " + e.getMessage());  // the next upload refreshes it
        }
    }

    private static void closeQuietly(ResponseBody body) {
        if (body != null) {
            body.close();
        }
    }
}
