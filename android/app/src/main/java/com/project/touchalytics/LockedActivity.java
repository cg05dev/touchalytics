package com.project.touchalytics;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.widget.TextView;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

/**
 * The lock screen (Req 8.4.3.1–8.4.3.2, SDD 9.1). It replaces the whole task, so Back and Recents
 * cannot return to the use case; the only way on is to log in again, which starts a new session.
 */
public class LockedActivity extends AppCompatActivity {
    private static final String EXTRA_USER_ID = "lockedUserId";

    /** Ends the session's task and shows the lock screen in its place. */
    public static void show(Context context, int userId) {
        Intent intent = new Intent(context, LockedActivity.class)
                .putExtra(EXTRA_USER_ID, userId)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        context.startActivity(intent);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_locked);
        ViewCompat.setOnApplyWindowInsetsListener(findViewById(R.id.lockedRoot), (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            v.setPadding(v.getPaddingLeft() + bars.left, v.getPaddingTop() + bars.top,
                    v.getPaddingRight() + bars.right, v.getPaddingBottom() + bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        int userId = getIntent().getIntExtra(EXTRA_USER_ID, 0);
        TextView message = findViewById(R.id.lockedMessage);
        message.setText(getString(R.string.locked_message, userId));
        findViewById(R.id.loginAgainButton).setOnClickListener(v -> loginAgain());

        // Back leads to login too, never to the use case (Req 8.4.3.2).
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                loginAgain();
            }
        });
    }

    private void loginAgain() {
        startActivity(new Intent(this, LoginActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }
}
