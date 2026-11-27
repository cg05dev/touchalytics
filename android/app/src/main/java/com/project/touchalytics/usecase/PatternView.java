package com.project.touchalytics.usecase;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.view.View;

import java.util.Random;

/**
 * A generated picture for the image-comparison task: shapes laid out from a seed. Two views with
 * the same seed draw the same picture, except that {@code altered} recolours and moves one
 * shape, so each pair has one difference to look for. No image files are bundled or downloaded.
 */
final class PatternView extends View {
    private static final int SHAPES = 9;
    private static final int[] PALETTE = {
            0xFFE76F51, 0xFFF4A261, 0xFFE9C46A, 0xFF2A9D8F, 0xFF264653,
            0xFF8AB17D, 0xFF6D597A, 0xFFB56576, 0xFF457B9D};

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int seed;
    private final boolean altered;

    PatternView(Context context, int seed, boolean altered) {
        super(context);
        this.seed = seed;
        this.altered = altered;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int w = getWidth();
        int h = getHeight();
        Random random = new Random(seed);
        canvas.drawColor(Color.rgb(240 - random.nextInt(30), 240 - random.nextInt(30), 235));
        int changed = random.nextInt(SHAPES);
        float unit = Math.min(w, h);
        for (int i = 0; i < SHAPES; i++) {
            float cx = w * (0.1f + 0.8f * random.nextFloat());
            float cy = h * (0.1f + 0.8f * random.nextFloat());
            float r = unit * (0.05f + 0.08f * random.nextFloat());
            int color = PALETTE[random.nextInt(PALETTE.length)];
            boolean circle = random.nextBoolean();
            if (altered && i == changed) {
                color = PALETTE[(indexOf(color) + 4) % PALETTE.length];
                cx = Math.min(w - r, cx + r * 0.8f);
            }
            paint.setColor(color);
            if (circle) {
                canvas.drawCircle(cx, cy, r, paint);
            } else {
                canvas.drawRect(cx - r, cy - r, cx + r, cy + r, paint);
            }
        }
    }

    private static int indexOf(int color) {
        for (int i = 0; i < PALETTE.length; i++) {
            if (PALETTE[i] == color) {
                return i;
            }
        }
        return 0;
    }
}
