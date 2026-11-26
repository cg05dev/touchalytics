package com.project.touchalytics;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ProgressBar;

import androidx.annotation.NonNull;
import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.snackbar.Snackbar;
import com.project.touchalytics.api.ApiClient;
import com.project.touchalytics.api.ApiModels;
import com.project.touchalytics.queue.AppDatabase;
import com.project.touchalytics.queue.ServerCount;
import com.project.touchalytics.session.SessionViewModel;
import com.project.touchalytics.session.UserIdInput;

import retrofit2.Call;
import retrofit2.Callback;
import retrofit2.Response;

/**
 * Login (SDD 5.1, Req 4.4.1): check the ID on the device, register it with the service
 * (201 new, 200 returning), read the stored count, then open the capture screen. The mode comes
 * from that count, so a returning user resumes where the server says they are (Req 4.4.1.2).
 */
public class LoginActivity extends AppCompatActivity {

    private Button loginButton;
    private EditText userIdInput;
    private ProgressBar progress;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_login);
        setSupportActionBar(findViewById(R.id.toolbar));

        loginButton = findViewById(R.id.loginButton);
        userIdInput = findViewById(R.id.userIDInput);
        progress = findViewById(R.id.loginProgress);
        loginButton.setOnClickListener(v -> login());
    }

    private void login() {
        UserIdInput input = UserIdInput.parse(userIdInput.getText().toString());
        if (!input.isValid()) {
            show(input.error);
            return;
        }
        int userId = input.userId;
        setBusy(true);
        ApiClient.api().registerUser(new ApiModels.UserRegistration(userId)).enqueue(new Callback<ApiModels.User>() {
            @Override
            public void onResponse(@NonNull Call<ApiModels.User> call, @NonNull Response<ApiModels.User> response) {
                if (response.isSuccessful()) {
                    readCount(userId);
                } else {
                    fail("Login failed: " + ApiModels.ApiError.describe(response.code(), response.errorBody()));
                }
            }

            @Override
            public void onFailure(@NonNull Call<ApiModels.User> call, @NonNull Throwable t) {
                fail(unreachable());
            }
        });
    }

    private void readCount(int userId) {
        ApiClient.api().strokeCount(userId).enqueue(new Callback<ApiModels.StrokeCount>() {
            @Override
            public void onResponse(@NonNull Call<ApiModels.StrokeCount> call,
                                   @NonNull Response<ApiModels.StrokeCount> response) {
                ApiModels.StrokeCount body = response.body();
                if (!response.isSuccessful() || body == null) {
                    fail("Could not read the stroke count: "
                            + ApiModels.ApiError.describe(response.code(), response.errorBody()));
                    return;
                }
                ServerCount count = new ServerCount(userId, body.count, body.required, System.currentTimeMillis());
                AppDatabase db = AppDatabase.get(LoginActivity.this);
                db.getQueryExecutor().execute(() -> {
                    db.queue().saveCount(count);
                    runOnUiThread(() -> open(userId));
                });
            }

            @Override
            public void onFailure(@NonNull Call<ApiModels.StrokeCount> call, @NonNull Throwable t) {
                fail(unreachable());
            }
        });
    }

    private void open(int userId) {
        setBusy(false);
        if (isFinishing() || isDestroyed()) {
            return;
        }
        Intent intent = new Intent(this, MainActivity.class);
        intent.putExtra(SessionViewModel.KEY_USER_ID, userId);
        startActivity(intent);
    }

    private String unreachable() {
        return "Cannot reach the service at " + ApiClient.baseUrl();
    }

    private void fail(String message) {
        setBusy(false);
        show(message);
    }

    private void show(String message) {
        Snackbar.make(loginButton, message, Snackbar.LENGTH_LONG).show();
    }

    private void setBusy(boolean busy) {
        loginButton.setEnabled(!busy);
        userIdInput.setEnabled(!busy);
        progress.setVisibility(busy ? View.VISIBLE : View.GONE);
    }
}
