package com.project.touchalytics.session;

import android.app.Application;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.lifecycle.AndroidViewModel;
import androidx.lifecycle.LiveData;
import androidx.lifecycle.MediatorLiveData;
import androidx.lifecycle.MutableLiveData;
import androidx.lifecycle.SavedStateHandle;

import com.project.touchalytics.api.ApiClient;
import com.project.touchalytics.api.ApiModels;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.capture.SwipeCaptureLayout;
import com.project.touchalytics.queue.AppDatabase;
import com.project.touchalytics.queue.QueuedStroke;
import com.project.touchalytics.queue.ServerCount;
import com.project.touchalytics.queue.StrokeQueueDao;
import com.project.touchalytics.queue.UploadWorker;

import java.util.OptionalDouble;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import retrofit2.Call;
import retrofit2.Callback;
import retrofit2.Response;

/**
 * Session control (SDD 5.1): the logged-in user, the mode, the counters and the stroke flow.
 *
 * <p>Everything that must survive rotation or process death (Req 4.4.5) is either in the
 * SavedStateHandle (user ID, session tag, sequence, previous stroke end, match counters, use
 * case) or in Room (queue, server count). Extraction and the queue insert run on one background
 * thread, so capture never waits (Req 9.5.2) and strokes enter the queue in capture order.
 */
public class SessionViewModel extends AndroidViewModel implements SwipeCaptureLayout.StrokeSink {
    private static final String TAG = "Session";
    public static final String KEY_USER_ID = "EXTRA_USER_ID";  // also the login intent extra
    private static final String KEY_SESSION_TAG = "sessionTag";
    private static final String KEY_SEQUENCE = "clientSequence";
    private static final String KEY_PREVIOUS_END = "previousEndT";
    private static final String KEY_MATCHES = "matches";
    private static final String KEY_NON_MATCHES = "nonMatches";
    private static final String KEY_USE_CASE = "useCase";

    private final SavedStateHandle state;
    private final StrokeQueueDao dao;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final StrokeProcessor processor;
    private final MediatorLiveData<SessionStatus> status = new MediatorLiveData<>();
    private final MutableLiveData<String> rejected = new MutableLiveData<>();
    private final int userId;

    private ServerCount serverCount;
    private Integer pending = 0;
    private Integer failed = 0;

    public SessionViewModel(@NonNull Application app, @NonNull SavedStateHandle state) {
        super(app);
        this.state = state;
        Integer id = state.get(KEY_USER_ID);
        this.userId = id == null ? -1 : id;
        this.dao = AppDatabase.get(app).queue();
        if (state.get(KEY_SESSION_TAG) == null) {
            state.set(KEY_SESSION_TAG, UUID.randomUUID().toString());  // one per login (SDD 9.1)
        }
        Double previousEnd = state.get(KEY_PREVIOUS_END);
        this.processor = new StrokeProcessor(previousEnd == null ? OptionalDouble.empty() : OptionalDouble.of(previousEnd));

        status.addSource(dao.serverCount(userId), c -> { serverCount = c; publish(); });
        status.addSource(dao.pendingCount(userId), n -> { pending = n; publish(); });
        status.addSource(dao.failedCount(userId), n -> { failed = n; publish(); });
        status.addSource(state.getLiveData(KEY_MATCHES, 0), n -> publish());
        status.addSource(state.getLiveData(KEY_NON_MATCHES, 0), n -> publish());

        UploadWorker.schedule(app);  // resume anything queued before a restart
    }

    public int userId() {
        return userId;
    }

    public LiveData<SessionStatus> status() {
        return status;
    }

    /** The reason of the latest dropped stroke, for a debug display. */
    public LiveData<String> rejected() {
        return rejected;
    }

    public String useCase() {
        String name = state.get(KEY_USE_CASE);
        return name == null ? "news" : name;
    }

    public void setUseCase(String name) {
        state.set(KEY_USE_CASE, name);  // counters and window are untouched (Req 2.4.3.1)
    }

    private void publish() {
        Integer matches = state.get(KEY_MATCHES);
        Integer nonMatches = state.get(KEY_NON_MATCHES);
        status.setValue(new SessionStatus(
                serverCount == null ? null : serverCount.count,
                serverCount == null ? null : serverCount.required,
                pending == null ? 0 : pending, failed == null ? 0 : failed,
                matches == null ? 0 : matches, nonMatches == null ? 0 : nonMatches));
    }

    /** Called by SwipeCapture on the UI thread for every finished stroke. */
    @Override
    public void onStroke(@NonNull CapturedStroke stroke) {
        SessionStatus now = status.getValue();
        boolean verify = now != null && now.mode == SessionStatus.Mode.VERIFICATION;
        worker.execute(() -> handle(stroke, verify));
    }

    private void handle(CapturedStroke stroke, boolean verify) {
        String clientStrokeId = UUID.randomUUID().toString();
        StrokeProcessor.Outcome outcome = processor.process(stroke, clientStrokeId, Build.MODEL);
        if (!outcome.accepted) {
            Log.d(TAG, "stroke dropped: " + outcome.rejectionReason);  // taps and short touches
            rejected.postValue(outcome.rejectionReason);
            return;
        }
        double end = processor.previousEndT().getAsDouble();
        main.post(() -> state.set(KEY_PREVIOUS_END, end));

        QueuedStroke row = new QueuedStroke();
        row.clientStrokeId = clientStrokeId;
        row.userId = userId;
        row.payload = outcome.strokeInput.toString();
        row.createdAtMs = System.currentTimeMillis();
        dao.insert(row);  // durable before any network call (Req 4.4.4)
        UploadWorker.schedule(getApplication());

        if (verify) {
            main.post(() -> authenticate(outcome));
        }
    }

    /** Verification (Req 4.3.2): only a 200 counts; 400, 503 and network errors are "no result". */
    private void authenticate(StrokeProcessor.Outcome outcome) {
        Integer seq = state.get(KEY_SEQUENCE);
        long sequence = seq == null ? 0 : seq;
        state.set(KEY_SEQUENCE, (int) sequence + 1);
        String tag = state.get(KEY_SESSION_TAG);
        ApiClient.api().authenticate(userId, ApiModels.authenticationRequest(outcome.features,
                outcome.clientStrokeId, tag, sequence)).enqueue(new Callback<ApiModels.AuthenticationResult>() {
            @Override
            public void onResponse(@NonNull Call<ApiModels.AuthenticationResult> call,
                                   @NonNull Response<ApiModels.AuthenticationResult> response) {
                ApiModels.AuthenticationResult body = response.body();
                if (response.isSuccessful() && body != null) {
                    String key = body.match ? KEY_MATCHES : KEY_NON_MATCHES;
                    Integer n = state.get(key);
                    state.set(key, (n == null ? 0 : n) + 1);
                } else {
                    Log.i(TAG, "no verification result: " + ApiModels.ApiError.describe(response.code(), response.errorBody()));
                }
            }

            @Override
            public void onFailure(@NonNull Call<ApiModels.AuthenticationResult> call, @NonNull Throwable t) {
                Log.i(TAG, "no verification result: " + t.getMessage());
            }
        });
    }

    @Override
    protected void onCleared() {
        worker.shutdown();
    }
}
