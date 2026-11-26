package com.project.touchalytics.usecase;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.os.SystemClock;
import android.view.Choreographer;
import android.view.View;

import androidx.annotation.NonNull;

import com.project.touchalytics.capture.SwipeCaptureLayout;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Random;

/**
 * The swipe game's board (Req 2.4.1.2): targets are thrown up from the bottom and fall back; the
 * user slices them with a swipe. It runs on a Choreographer frame loop and never handles touch
 * events: finger positions arrive from SwipeCapture, which records every sample (Req 2.4.5.2,
 * 2.2.3). Drawing is cheap, so a frame never delays event delivery.
 */
final class SwipeGameView extends View implements SwipeCaptureLayout.TouchPointListener,
        Choreographer.FrameCallback {
    private static final float GRAVITY = 1400f;   // dp per s²
    private static final long TRAIL_MS = 180;
    private static final long SPAWN_MS = 750;
    private static final int[] COLORS = {0xFFE63946, 0xFFF4A261, 0xFF2A9D8F, 0xFF8338EC, 0xFFFFBE0B};

    private static final class Target {
        float x;
        float y;
        float vx;
        float vy;
        float r;
        int color;
        long slicedAt = -1;
    }

    private static final class TrailPoint {
        final float x;
        final float y;
        final long at;

        TrailPoint(float x, float y, long at) {
            this.x = x;
            this.y = y;
            this.at = at;
        }
    }

    private final float density;
    private final Random random = new Random();
    private final List<Target> targets = new ArrayList<>();
    private final List<TrailPoint> trail = new ArrayList<>();
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private long lastFrameNs;
    private long lastSpawn;
    private boolean running;
    private int score;
    private int missed;

    SwipeGameView(Context context) {
        super(context);
        density = context.getResources().getDisplayMetrics().density;
        text.setTextSize(18 * density);
        text.setColor(Color.DKGRAY);
        paint.setStrokeCap(Paint.Cap.ROUND);
        setBackgroundColor(0xFFF7F3E8);
    }

    void start() {
        if (!running) {
            running = true;
            lastFrameNs = 0;
            Choreographer.getInstance().postFrameCallback(this);
        }
    }

    void stop() {
        running = false;
        Choreographer.getInstance().removeFrameCallback(this);
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        start();
    }

    @Override
    protected void onDetachedFromWindow() {
        stop();
        super.onDetachedFromWindow();
    }

    @Override
    public void doFrame(long frameTimeNanos) {
        if (!running) {
            return;
        }
        float dt = lastFrameNs == 0 ? 0 : Math.min(0.05f, (frameTimeNanos - lastFrameNs) / 1e9f);
        lastFrameNs = frameTimeNanos;
        step(dt, SystemClock.uptimeMillis());
        invalidate();
        Choreographer.getInstance().postFrameCallback(this);
    }

    private void step(float dt, long now) {
        int w = getWidth();
        int h = getHeight();
        if (w == 0 || h == 0) {
            return;
        }
        if (now - lastSpawn > SPAWN_MS) {
            lastSpawn = now;
            spawn(w, h);
        }
        for (Iterator<Target> it = targets.iterator(); it.hasNext(); ) {
            Target t = it.next();
            t.vy += GRAVITY * density * dt;
            t.x += t.vx * dt;
            t.y += t.vy * dt;
            boolean gone = t.y - t.r > h && t.vy > 0;
            if (gone || (t.slicedAt >= 0 && now - t.slicedAt > 300)) {
                if (gone && t.slicedAt < 0) {
                    missed++;
                }
                it.remove();
            }
        }
        while (!trail.isEmpty() && now - trail.get(0).at > TRAIL_MS) {
            trail.remove(0);
        }
    }

    private void spawn(int w, int h) {
        Target t = new Target();
        t.r = (22 + random.nextInt(14)) * density;
        t.x = w * (0.2f + 0.6f * random.nextFloat());
        t.y = h + t.r;
        // Peak somewhere in the upper half: v² = 2 g d.
        float rise = h * (0.55f + 0.3f * random.nextFloat());
        t.vy = (float) -Math.sqrt(2 * GRAVITY * density * rise);
        t.vx = (w / 2f - t.x) * (0.3f + 0.4f * random.nextFloat());
        t.color = COLORS[random.nextInt(COLORS.length)];
        targets.add(t);
    }

    @Override
    public void onTouchPoint(float x, float y, int phase) {
        long now = SystemClock.uptimeMillis();
        if (phase == DOWN || phase == CANCEL) {
            trail.clear();
        }
        if (phase == CANCEL) {
            return;
        }
        if (!trail.isEmpty()) {
            TrailPoint last = trail.get(trail.size() - 1);
            for (Target t : targets) {
                if (t.slicedAt < 0 && GameGeometry.segmentHitsCircle(last.x, last.y, x, y, t.x, t.y, t.r)) {
                    t.slicedAt = now;
                    score++;
                }
            }
        }
        trail.add(new TrailPoint(x, y, now));
    }

    @Override
    protected void onDraw(@NonNull Canvas canvas) {
        long now = SystemClock.uptimeMillis();
        paint.setStyle(Paint.Style.FILL);
        for (Target t : targets) {
            paint.setColor(t.color);
            if (t.slicedAt < 0) {
                canvas.drawCircle(t.x, t.y, t.r, paint);
            } else {
                float spread = (now - t.slicedAt) * 0.15f * density;
                paint.setAlpha(Math.max(0, 255 - (int) ((now - t.slicedAt) * 0.85f)));
                canvas.drawCircle(t.x - spread, t.y, t.r * 0.7f, paint);
                canvas.drawCircle(t.x + spread, t.y, t.r * 0.7f, paint);
            }
        }
        paint.setColor(0xFF1D3557);
        for (int i = 1; i < trail.size(); i++) {
            TrailPoint a = trail.get(i - 1);
            TrailPoint b = trail.get(i);
            float age = Math.min(1f, (now - b.at) / (float) TRAIL_MS);
            paint.setAlpha((int) (220 * (1 - age)));
            paint.setStrokeWidth((2 + 6 * (1 - age)) * density);
            canvas.drawLine(a.x, a.y, b.x, b.y, paint);
        }
        canvas.drawText("Sliced " + score + " · Missed " + missed, 12 * density, 28 * density, text);
    }
}
