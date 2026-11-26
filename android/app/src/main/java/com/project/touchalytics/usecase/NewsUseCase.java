package com.project.touchalytics.usecase;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Bitmap;
import android.view.Gravity;
import android.view.View;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.annotation.NonNull;

import com.google.android.material.floatingactionbutton.FloatingActionButton;
import com.project.touchalytics.R;
import com.project.touchalytics.capture.SwipeCaptureLayout;

/** The Phase 1 reading task (Req 2.4.1.3): a news site in a WebView, with back and forward buttons. */
public final class NewsUseCase implements UseCase {
    public static final String HOME = "https://www.nytimes.com/";

    @NonNull
    @Override
    public String name() {
        return "news";
    }

    @NonNull
    @Override
    public String label() {
        return "News";
    }

    @SuppressLint("SetJavaScriptEnabled")
    @NonNull
    @Override
    public View createView(@NonNull Context context, @NonNull SwipeCaptureLayout capture) {
        FrameLayout root = new FrameLayout(context);
        WebView web = new WebView(context);
        root.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT));

        int margin = Math.round(16 * context.getResources().getDisplayMetrics().density);
        FloatingActionButton back = fab(context, R.drawable.baseline_arrow_back_24, R.string.previous_page);
        FloatingActionButton forward = fab(context, R.drawable.baseline_arrow_forward_24, R.string.next_page);
        root.addView(back, fabParams(Gravity.BOTTOM | Gravity.START, margin));
        root.addView(forward, fabParams(Gravity.BOTTOM | Gravity.END, margin));
        back.setOnClickListener(v -> web.goBack());
        forward.setOnClickListener(v -> web.goForward());

        web.getSettings().setJavaScriptEnabled(true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                back.setEnabled(view.canGoBack());
                forward.setEnabled(view.canGoForward());
            }
        });
        back.setEnabled(false);
        forward.setEnabled(false);
        web.loadUrl(HOME);
        return root;
    }

    @Override
    public void destroyView(@NonNull View view, @NonNull SwipeCaptureLayout capture) {
        WebView web = (WebView) ((FrameLayout) view).getChildAt(0);
        web.stopLoading();
        web.destroy();
    }

    private static FloatingActionButton fab(Context context, int icon, int description) {
        FloatingActionButton fab = new FloatingActionButton(context);
        fab.setImageResource(icon);
        fab.setContentDescription(context.getString(description));
        fab.setSize(FloatingActionButton.SIZE_MINI);
        return fab;
    }

    private static FrameLayout.LayoutParams fabParams(int gravity, int margin) {
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT, gravity);
        p.setMargins(margin, margin, margin, margin);
        return p;
    }
}
