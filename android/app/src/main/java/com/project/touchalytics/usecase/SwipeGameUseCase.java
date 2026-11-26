package com.project.touchalytics.usecase;

import android.content.Context;
import android.view.View;

import androidx.annotation.NonNull;

import com.project.touchalytics.capture.SwipeCaptureLayout;

/** The Fruit Ninja–style game (Req 2.4.1.2): slice targets thrown across the screen. */
public final class SwipeGameUseCase implements UseCase {

    @NonNull
    @Override
    public String name() {
        return "swipe-game";
    }

    @NonNull
    @Override
    public String label() {
        return "Swipe game";
    }

    @NonNull
    @Override
    public View createView(@NonNull Context context, @NonNull SwipeCaptureLayout capture) {
        SwipeGameView game = new SwipeGameView(context);
        capture.addTouchPointListener(game);
        return game;
    }

    @Override
    public void destroyView(@NonNull View view, @NonNull SwipeCaptureLayout capture) {
        SwipeGameView game = (SwipeGameView) view;
        capture.removeTouchPointListener(game);
        game.stop();
    }
}
