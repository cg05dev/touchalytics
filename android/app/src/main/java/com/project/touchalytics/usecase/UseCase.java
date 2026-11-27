package com.project.touchalytics.usecase;

import android.content.Context;
import android.view.View;

import androidx.annotation.NonNull;

import com.project.touchalytics.capture.SwipeCaptureLayout;

/**
 * A screen that gives the user a reason to swipe (Req 2.3.1). It only draws: SwipeCapture records
 * every stroke, and a use case never reads touch data itself (Req 2.4.2.1). A use case that needs
 * finger positions registers a {@link SwipeCaptureLayout.TouchPointListener}.
 *
 * <p>Adding one is a new class plus a line in {@link UseCaseRegistry}; nothing in capture,
 * extraction, the queue, the REST client or the classifier changes (Req 2.4.2.2).
 */
public interface UseCase {

    /** The name stored with every stroke: {@code ^[a-z][a-z0-9-]{1,31}$} (Req 2.4.4.1). */
    @NonNull
    String name();

    /** What the selector shows (Req 2.4.5.1). */
    @NonNull
    String label();

    /** Builds the screen. It is placed inside {@code capture}. */
    @NonNull
    View createView(@NonNull Context context, @NonNull SwipeCaptureLayout capture);

    /** Called before the view is removed, to stop animations and listeners. */
    default void destroyView(@NonNull View view, @NonNull SwipeCaptureLayout capture) {
    }
}
