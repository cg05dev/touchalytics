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
import com.project.touchalytics.api.StrokePayload;
import com.project.touchalytics.capture.CapturedStroke;
import com.project.touchalytics.capture.SwipeCaptureLayout;
import com.project.touchalytics.queue.AppDatabase;
import com.project.touchalytics.queue.QueuedStroke;
import com.project.touchalytics.queue.ServerCount;
import com.project.touchalytics.queue.StrokeQueueDao;
import com.project.touchalytics.queue.UploadWorker;
import com.project.touchalytics.usecase.UseCase;
import com.project.touchalytics.usecase.UseCaseRegistry;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.OptionalDouble;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import retrofit2.Call;
import retrofit2.Callback;
import retrofit2.Response;

/**
 * Session control (SDD 5.1, 9.1): the logged-in user, the mode, the counters, the stroke flow
 * and continuous authentication.
 *
 * <p>Everything that must survive rotation or process death (Req 4.4.5) is either in the
 * SavedStateHandle (user ID, session tag, previous stroke end, use case, swiper label, the
 * {@link AuthSession} snapshot) or in Room (queue, server count). Extraction and the queue insert
 * run on one background thread, so capture never waits (Req 9.5.2, 8.4.1.2) and strokes enter
 * the queue in capture order.
 */
public class SessionViewModel extends AndroidViewModel implements SwipeCaptureLayout.StrokeSink {
    private static final String TAG = "Session";
    public static final String KEY_USER_ID = "EXTRA_USER_ID";  // also the login intent extra
    private static final String KEY_SESSION_TAG = "sessionTag";
    private static final String KEY_PREVIOUS_END = "previousEndT";
    private static final String KEY_USE_CASE = "useCase";
    private static final String KEY_SWIPER = "swiperLabel";
    private static final String KEY_AUTH = "auth.";

    private final SavedStateHandle state;
    private final StrokeQueueDao dao;
    private final AuthPolicyStore policies;
    private final AuthSession auth;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final StrokeProcessor processor;
    private final MediatorLiveData<SessionStatus> status = new MediatorLiveData<>();
    private final MutableLiveData<Boolean> locked = new MutableLiveData<>(false);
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
        this.policies = new AuthPolicyStore(app);
        if (state.get(KEY_SESSION_TAG) == null) {
            state.set(KEY_SESSION_TAG, UUID.randomUUID().toString());  // one per login (SDD 9.1)
        }
        Double previousEnd = state.get(KEY_PREVIOUS_END);
        this.processor = new StrokeProcessor(previousEnd == null ? OptionalDouble.empty() : OptionalDouble.of(previousEnd));
        this.auth = restoreAuth();
        auth.setEvaluation(swiperLabel() != null);
        locked.setValue(auth.isLocked());

        status.addSource(dao.serverCount(userId), c -> { serverCount = c; publish(); });
        status.addSource(dao.pendingCount(userId), n -> { pending = n; publish(); });
        status.addSource(dao.failedCount(userId), n -> { failed = n; publish(); });

        UploadWorker.schedule(app);  // resume anything queued before a restart
    }

    public int userId() {
        return userId;
    }

    public LiveData<SessionStatus> status() {
        return status;
    }

    /** True once the session is locked (Req 8.4.3). The screen must then leave the use case. */
    public LiveData<Boolean> locked() {
        return locked;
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
        publish();  // the strip shows this use case's enrollment share (D14)
    }

    // ---------------------------------------------------------------- debug screen (SDD 9.1)

    public AuthPolicy policy() {
        return auth.policy();
    }

    /** Applies K and N now and keeps them for later sessions; no retraining (Req 8.4.4). */
    public void setPolicy(AuthPolicy policy) {
        policies.save(policy);
        boolean lockedNow = auth.setPolicy(policy);
        saveAuth();
        publish();
        if (lockedNow) {
            onLocked();
        }
    }

    /** Who is swiping, for evaluation sessions; empty or null ends evaluation. */
    public String swiperLabel() {
        String label = state.get(KEY_SWIPER);
        return label == null || label.trim().isEmpty() ? null : label.trim();
    }

    public void setSwiperLabel(String label) {
        String clean = label == null ? "" : label.trim();
        if (clean.length() > 64) {
            clean = clean.substring(0, 64);  // the contract's maximum
        }
        state.set(KEY_SWIPER, clean);
        auth.setEvaluation(!clean.isEmpty());
        saveAuth();
        publish();
    }

    // ---------------------------------------------------------------- stroke flow

    private void publish() {
        status.setValue(new SessionStatus(
                serverCount == null ? null : serverCount.count,
                serverCount == null ? null : serverCount.required,
                pending == null ? 0 : pending, failed == null ? 0 : failed,
                auth.matches(), auth.nonMatches(), auth.isLocked(), swiperLabel(),
                serverCount == null ? null : UseCaseProgress.of(ServerCount.decode(serverCount.byUseCase),
                        serverCount.perUseCaseMax, useCase(), USE_CASE_LABELS)));
    }

    /** Every use case's name to its label, in selector order. */
    private static final Map<String, String> USE_CASE_LABELS = new LinkedHashMap<>();

    static {
        for (UseCase u : UseCaseRegistry.ALL) {
            USE_CASE_LABELS.put(u.name(), u.label());
        }
    }

    /** Called by SwipeCapture on the UI thread for every finished stroke. */
    @Override
    public void onStroke(@NonNull CapturedStroke stroke) {
        if (auth.isLocked()) {
            return;  // capture stops once locked (Req 8.4.3.1)
        }
        SessionStatus now = status.getValue();
        boolean verify = now != null && now.mode == SessionStatus.Mode.VERIFICATION;
        String tag = state.get(KEY_SESSION_TAG);
        String swiper = swiperLabel();  // read here, on the UI thread, with the stroke it labels
        worker.execute(() -> handle(stroke, verify, tag, swiper));
    }

    private void handle(CapturedStroke stroke, boolean verify, String tag, String swiper) {
        String clientStrokeId = UUID.randomUUID().toString();
        // These let the service keep another swiper's or a locked session's strokes out of training (D13).
        StrokeProcessor.Outcome outcome = processor.process(stroke, clientStrokeId, Build.MODEL, tag, swiper,
                verify ? StrokePayload.VERIFICATION : StrokePayload.ENROLLMENT);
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
            main.post(() -> authenticate(outcome, swiper));  // posted in capture order, so sequences are too
        }
    }

    /**
     * Verification in the background of every use case (Req 8.4.1). Only a 200 is a result;
     * 400, 503 and network errors add nothing to the window (Req 8.4.2.2).
     */
    private void authenticate(StrokeProcessor.Outcome outcome, String swiper) {
        if (auth.isLocked()) {
            return;
        }
        AuthSession.Ticket ticket = auth.next();
        saveAuth();
        String tag = state.get(KEY_SESSION_TAG);
        ApiClient.api().authenticate(userId, ApiModels.authenticationRequest(outcome.features,
                outcome.clientStrokeId, tag, ticket.sequence, swiper))
                .enqueue(new Callback<ApiModels.AuthenticationResult>() {
                    @Override
                    public void onResponse(@NonNull Call<ApiModels.AuthenticationResult> call,
                                           @NonNull Response<ApiModels.AuthenticationResult> response) {
                        ApiModels.AuthenticationResult body = response.body();
                        if (response.isSuccessful() && body != null) {
                            record(ticket, body.match ? AuthSession.Result.MATCH : AuthSession.Result.MISMATCH);
                        } else {
                            Log.i(TAG, "no verification result: "
                                    + ApiModels.ApiError.describe(response.code(), response.errorBody()));
                            record(ticket, AuthSession.Result.NO_RESULT);
                        }
                    }

                    @Override
                    public void onFailure(@NonNull Call<ApiModels.AuthenticationResult> call, @NonNull Throwable t) {
                        Log.i(TAG, "no verification result: " + t.getMessage());
                        record(ticket, AuthSession.Result.NO_RESULT);
                    }
                });
    }

    private void record(AuthSession.Ticket ticket, AuthSession.Result result) {
        boolean lockedNow = auth.onResult(ticket, result);
        saveAuth();
        publish();
        if (lockedNow) {
            Log.i(TAG, "session locked: " + auth.policy() + " mismatches");
            onLocked();
        }
    }

    /**
     * Queue the lock report (D13), then leave the use case. Every stroke captured before the lock
     * was handed to {@link #worker} first, so it is ahead of the report in the queue.
     */
    private void onLocked() {
        AuthPolicy policy = auth.policy();
        String tag = state.get(KEY_SESSION_TAG);
        long now = System.currentTimeMillis();
        if (tag != null) {
            String clientLockId = UUID.randomUUID().toString();
            String payload = StrokePayload.lockReport(clientLockId, tag, policy, now).toString();
            worker.execute(() -> {
                QueuedStroke row = new QueuedStroke();
                row.kind = QueuedStroke.KIND_LOCK;
                row.clientStrokeId = clientLockId;
                row.userId = userId;
                row.payload = payload;
                row.createdAtMs = now;
                dao.insert(row);
                UploadWorker.schedule(getApplication());
            });
        }
        locked.setValue(true);
    }

    // ---------------------------------------------------------------- persistence

    private AuthSession restoreAuth() {
        AuthPolicy policy = policies.load();
        Long next = state.get(KEY_AUTH + "next");
        if (next == null) {
            return new AuthSession(policy);
        }
        AuthSession.Snapshot s = new AuthSession.Snapshot();
        s.nextSequence = next;
        s.epoch = valueOr(state.get(KEY_AUTH + "epoch"), 0);
        s.matches = valueOr(state.get(KEY_AUTH + "matches"), 0);
        s.nonMatches = valueOr(state.get(KEY_AUTH + "nonMatches"), 0);
        Boolean wasLocked = state.get(KEY_AUTH + "locked");
        s.locked = wasLocked != null && wasLocked;
        long[] sequences = state.get(KEY_AUTH + "sequences");
        boolean[] matches = state.get(KEY_AUTH + "results");
        if (sequences != null && matches != null && sequences.length == matches.length) {
            s.windowSequences = sequences;
            s.windowMatches = matches;
        }
        return AuthSession.restore(policy, s);
    }

    private void saveAuth() {
        AuthSession.Snapshot s = auth.snapshot();
        state.set(KEY_AUTH + "next", s.nextSequence);
        state.set(KEY_AUTH + "epoch", s.epoch);
        state.set(KEY_AUTH + "matches", s.matches);
        state.set(KEY_AUTH + "nonMatches", s.nonMatches);
        state.set(KEY_AUTH + "locked", s.locked);
        state.set(KEY_AUTH + "sequences", s.windowSequences);
        state.set(KEY_AUTH + "results", s.windowMatches);
    }

    private static int valueOr(Integer value, int fallback) {
        return value == null ? fallback : value;
    }

    @Override
    protected void onCleared() {
        worker.shutdown();
    }
}
