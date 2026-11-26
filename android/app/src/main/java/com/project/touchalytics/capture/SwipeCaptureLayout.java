package com.project.touchalytics.capture;

import android.content.Context;
import android.os.SystemClock;
import android.util.AttributeSet;
import android.view.Display;
import android.view.MotionEvent;
import android.widget.FrameLayout;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import com.project.touchalytics.features.StrokePoint;

import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * SwipeCapture (Req 2.4.2, SDD 3.1): the wrapper every use case sits inside.
 *
 * <p>It sees each touch event before any child, records it, and then passes it on unchanged, so
 * the WebView, gallery or game behaves as before. It is the only code in the app that reads
 * {@code MotionEvent} coordinates, pressure, size, orientation or time (Req 2.4.2.1). Use cases
 * that need live finger positions (the game) register a {@link TouchPointListener} instead of
 * handling touches themselves.
 */
public class SwipeCaptureLayout extends FrameLayout {

    /** Receives each finished stroke, on the UI thread. Do heavy work elsewhere. */
    public interface StrokeSink {
        void onStroke(@NonNull CapturedStroke stroke);
    }

    /** Receives each recorded sample as it arrives (Req 2.2.3: real points only). */
    public interface TouchPointListener {
        int DOWN = 0;
        int MOVE = 1;
        int UP = 2;
        int CANCEL = 3;

        void onTouchPoint(float x, float y, int phase);
    }

    private final StrokeRecorder recorder = new StrokeRecorder();
    private final List<TouchPointListener> listeners = new CopyOnWriteArrayList<>();
    private int activePointerId = MotionEvent.INVALID_POINTER_ID;
    @Nullable private String useCase;
    @Nullable private StrokeSink sink;

    public SwipeCaptureLayout(@NonNull Context context) {
        super(context);
    }

    public SwipeCaptureLayout(@NonNull Context context, @Nullable AttributeSet attrs) {
        super(context, attrs);
    }

    /** The use-case name every following stroke is tagged with (Req 2.4.4). */
    public void setUseCase(@Nullable String useCase) {
        recorder.cancel();  // a stroke never spans two use cases
        this.useCase = useCase;
    }

    public void setStrokeSink(@Nullable StrokeSink sink) {
        this.sink = sink;
    }

    public void addTouchPointListener(@NonNull TouchPointListener listener) {
        listeners.add(listener);
    }

    public void removeTouchPointListener(@NonNull TouchPointListener listener) {
        listeners.remove(listener);
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        record(event);
        return super.dispatchTouchEvent(event);
    }

    /**
     * Claims gestures no child consumed (the game draws but does not handle touches), so the
     * rest of the gesture is still delivered here and recorded. Reads nothing from the event.
     */
    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_UP) {
            performClick();
        }
        return true;
    }

    @Override
    public boolean performClick() {
        return super.performClick();
    }

    private void record(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                if (useCase == null) {
                    return;
                }
                activePointerId = event.getPointerId(0);
                long offset = System.currentTimeMillis() - SystemClock.uptimeMillis();
                StrokePoint first = sample(event, 0, -1);
                recorder.down(first, useCase, rotation(), offset);
                notify(first, TouchPointListener.DOWN);
                break;
            }
            case MotionEvent.ACTION_POINTER_DOWN:
                discard();  // a second finger makes it a gesture, not a stroke
                break;
            case MotionEvent.ACTION_MOVE: {
                int index = event.findPointerIndex(activePointerId);
                if (index < 0 || !recorder.isRecording()) {
                    return;
                }
                // Android batches samples: read every historical one first (Req 2.4.5.2).
                for (int h = 0; h < event.getHistorySize(); h++) {
                    StrokePoint p = sample(event, index, h);
                    recorder.move(p);
                    notify(p, TouchPointListener.MOVE);
                }
                StrokePoint p = sample(event, index, -1);
                recorder.move(p);
                notify(p, TouchPointListener.MOVE);
                break;
            }
            case MotionEvent.ACTION_UP: {
                int index = event.findPointerIndex(activePointerId);
                activePointerId = MotionEvent.INVALID_POINTER_ID;
                if (index < 0) {
                    recorder.cancel();
                    return;
                }
                StrokePoint last = sample(event, index, -1);
                CapturedStroke stroke = recorder.up(last);
                notify(last, TouchPointListener.UP);
                if (stroke != null && sink != null) {
                    sink.onStroke(stroke);
                }
                break;
            }
            case MotionEvent.ACTION_CANCEL:
                discard();
                break;
            default:
                break;
        }
    }

    private void discard() {
        if (recorder.isRecording()) {
            recorder.cancel();
            for (TouchPointListener l : listeners) {
                l.onTouchPoint(0, 0, TouchPointListener.CANCEL);
            }
        }
        activePointerId = MotionEvent.INVALID_POINTER_ID;
    }

    private void notify(StrokePoint p, int phase) {
        for (TouchPointListener l : listeners) {
            l.onTouchPoint((float) p.x, (float) p.y, phase);
        }
    }

    /** One sample: the current values when {@code history} is -1, else a historical one. */
    private static StrokePoint sample(MotionEvent e, int index, int history) {
        if (history < 0) {
            return new StrokePoint(e.getX(index), e.getY(index), e.getEventTime(),
                    e.getPressure(index), e.getSize(index), e.getOrientation(index));
        }
        return new StrokePoint(e.getHistoricalX(index, history), e.getHistoricalY(index, history),
                e.getHistoricalEventTime(history), e.getHistoricalPressure(index, history),
                e.getHistoricalSize(index, history), e.getHistoricalOrientation(index, history));
    }

    private int rotation() {
        Display display = getDisplay();
        return display == null ? 0 : display.getRotation();
    }
}
