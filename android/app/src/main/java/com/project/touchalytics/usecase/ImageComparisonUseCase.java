package com.project.touchalytics.usecase;

import android.content.Context;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;
import androidx.viewpager2.widget.ViewPager2;

import com.project.touchalytics.R;
import com.project.touchalytics.capture.SwipeCaptureLayout;

/**
 * Image comparison (Req 2.4.1.1): a gallery of picture pairs. The user swipes sideways to move
 * between pairs and looks for the one difference in each.
 */
public final class ImageComparisonUseCase implements UseCase {
    static final int PAIRS = 200;

    @NonNull
    @Override
    public String name() {
        return "image-comparison";
    }

    @NonNull
    @Override
    public String label() {
        return "Image comparison";
    }

    @NonNull
    @Override
    public View createView(@NonNull Context context, @NonNull SwipeCaptureLayout capture) {
        ViewPager2 pager = new ViewPager2(context);
        pager.setAdapter(new PairAdapter());
        return pager;
    }

    private static final class PairAdapter extends RecyclerView.Adapter<PairAdapter.Holder> {
        static final class Holder extends RecyclerView.ViewHolder {
            final LinearLayout page;
            final TextView caption;

            Holder(LinearLayout page, TextView caption) {
                super(page);
                this.page = page;
                this.caption = caption;
            }
        }

        @NonNull
        @Override
        public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            Context context = parent.getContext();
            LinearLayout page = new LinearLayout(context);
            page.setOrientation(LinearLayout.VERTICAL);
            page.setLayoutParams(new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT));
            int pad = Math.round(12 * context.getResources().getDisplayMetrics().density);
            page.setPadding(pad, pad, pad, pad);
            TextView caption = new TextView(context);
            caption.setGravity(Gravity.CENTER);
            caption.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
            page.addView(caption, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT));
            return new Holder(page, caption);
        }

        @Override
        public void onBindViewHolder(@NonNull Holder holder, int position) {
            Context context = holder.page.getContext();
            holder.caption.setText(context.getString(R.string.pair_caption, position + 1, PAIRS));
            while (holder.page.getChildCount() > 1) {
                holder.page.removeViewAt(1);
            }
            int gap = Math.round(8 * context.getResources().getDisplayMetrics().density);
            for (int i = 0; i < 2; i++) {
                PatternView picture = new PatternView(context, 7919 * (position + 1), i == 1);
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
                p.topMargin = gap;
                holder.page.addView(picture, p);
            }
        }

        @Override
        public int getItemCount() {
            return PAIRS;
        }
    }
}
