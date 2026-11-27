package com.project.touchalytics;

import android.os.Bundle;
import android.text.TextUtils;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.Spinner;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.appbar.MaterialToolbar;
import com.project.touchalytics.capture.SwipeCaptureLayout;
import com.project.touchalytics.session.AuthPolicy;
import com.project.touchalytics.session.SessionViewModel;
import com.project.touchalytics.usecase.UseCase;
import com.project.touchalytics.usecase.UseCaseRegistry;

import java.util.ArrayList;
import java.util.List;

/**
 * The capture screen (SDD 3.2, 5.1): a toolbar with the use-case selector, the status strip,
 * and the active use case inside SwipeCapture. Session state lives in {@link SessionViewModel},
 * so rotation keeps the user, mode, counters, window and queue (Req 4.4.5). When the session
 * locks, this screen is replaced by {@link LockedActivity} (Req 8.4.3.1).
 */
public class MainActivity extends AppCompatActivity {

    private SessionViewModel session;
    private SwipeCaptureLayout capture;
    private UseCase activeCase;
    private View activeView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (getIntent().getIntExtra(SessionViewModel.KEY_USER_ID, -1) <= 0) {
            finish();  // only reachable through login (Req 4.4.1)
            return;
        }
        setContentView(R.layout.activity_main);
        View root = findViewById(R.id.mainRoot);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        session = new ViewModelProvider(this).get(SessionViewModel.class);
        session.locked().observe(this, isLocked -> {
            if (isLocked) {
                if (capture != null) {
                    capture.setUseCase(null);  // stop capture before the screen goes
                }
                LockedActivity.show(this, session.userId());
                finish();
            }
        });

        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setTitle(getString(R.string.user_title, session.userId()));
        setSupportActionBar(toolbar);
        toolbar.setOnLongClickListener(v -> {  // hidden debug screen (SDD 9.1)
            showDebugDialog();
            return true;
        });

        TextView strip = findViewById(R.id.statusStrip);
        session.status().observe(this, status -> strip.setText(status.text()));

        capture = findViewById(R.id.capture);
        capture.setStrokeSink(session);

        Spinner selector = findViewById(R.id.useCaseSelector);
        List<String> labels = new ArrayList<>();
        for (UseCase u : UseCaseRegistry.ALL) {
            labels.add(u.label());
        }
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, labels);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        selector.setAdapter(adapter);
        int index = UseCaseRegistry.indexOf(session.useCase());
        selector.setSelection(index, false);
        show(UseCaseRegistry.ALL.get(index));
        selector.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                show(UseCaseRegistry.ALL.get(position));
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
    }

    /** K, N and the evaluation swiper label (Req 8.4.4, SDD 9.1). */
    private void showDebugDialog() {
        View form = getLayoutInflater().inflate(R.layout.dialog_session_debug, null);
        EditText k = form.findViewById(R.id.debugK);
        EditText n = form.findViewById(R.id.debugN);
        EditText swiper = form.findViewById(R.id.debugSwiper);
        AuthPolicy current = session.policy();
        k.setText(String.valueOf(current.k));
        n.setText(String.valueOf(current.n));
        String label = session.swiperLabel();
        swiper.setText(label == null ? "" : label);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(R.string.debug_title)
                .setView(form)
                .setPositiveButton(R.string.debug_apply, null)
                .setNegativeButton(android.R.string.cancel, null)
                .show();
        // Validate before closing: a bad K or N keeps the dialog open with the reason.
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            int kValue = parse(k.getText().toString());
            int nValue = parse(n.getText().toString());
            String error = AuthPolicy.validate(kValue, nValue);
            if (error != null) {
                (error.startsWith("N") ? n : k).setError(error);
                return;
            }
            session.setSwiperLabel(swiper.getText().toString());
            session.setPolicy(new AuthPolicy(kValue, nValue));
            dialog.dismiss();
        });
    }

    private static int parse(String text) {
        if (TextUtils.isEmpty(text) || !TextUtils.isDigitsOnly(text) || text.length() > 3) {
            return -1;
        }
        return Integer.parseInt(text);
    }

    /** Swap the use case. The count and the verification window are untouched (Req 2.4.3.1). */
    private void show(UseCase useCase) {
        if (useCase == activeCase) {
            return;
        }
        if (activeView != null) {
            activeCase.destroyView(activeView, capture);
            capture.removeView(activeView);
        }
        activeCase = useCase;
        session.setUseCase(useCase.name());
        capture.setUseCase(useCase.name());
        activeView = useCase.createView(this, capture);
        capture.addView(activeView, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));
    }

    @Override
    protected void onDestroy() {
        if (activeView != null) {
            activeCase.destroyView(activeView, capture);
            capture.removeView(activeView);
            activeView = null;
        }
        if (capture != null) {
            capture.setStrokeSink(null);
        }
        super.onDestroy();
    }
}
