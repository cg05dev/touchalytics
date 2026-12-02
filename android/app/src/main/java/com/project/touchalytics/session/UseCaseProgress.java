package com.project.touchalytics.session;

import java.util.Map;

/**
 * Enrollment progress in the current use case (docs/decisions.md D14). Each use case counts at
 * most {@code cap} strokes toward the 50, so the strip shows this use case's share and, once it is
 * full, which use case to switch to. Pure Java.
 */
public final class UseCaseProgress {
    public final String label;
    public final int counted;
    public final int cap;
    /** The label of the use case to switch to, when this one is full; otherwise null. */
    public final String switchTo;

    private UseCaseProgress(String label, int counted, int cap, String switchTo) {
        this.label = label;
        this.counted = counted;
        this.cap = cap;
        this.switchTo = switchTo;
    }

    /**
     * @param byUseCase the server's usable strokes per use case, or null from an older server
     * @param labels    every use case name to its label, in selector order
     * @return null when the server sent no per-use-case counts
     */
    public static UseCaseProgress of(Map<String, Integer> byUseCase, int cap, String current,
                                     Map<String, String> labels) {
        if (byUseCase == null || byUseCase.isEmpty() || cap <= 0) {
            return null;
        }
        int counted = counted(byUseCase, current, cap);
        String switchTo = null;
        if (counted >= cap) {
            int fewest = cap;
            for (Map.Entry<String, String> e : labels.entrySet()) {  // fewest first, then selector order
                int n = counted(byUseCase, e.getKey(), cap);
                if (!e.getKey().equals(current) && n < fewest) {
                    fewest = n;
                    switchTo = e.getValue();
                }
            }
        }
        String label = labels.containsKey(current) ? labels.get(current) : current;
        return new UseCaseProgress(label, counted, cap, switchTo);
    }

    private static int counted(Map<String, Integer> byUseCase, String name, int cap) {
        Integer n = byUseCase.get(name);
        return n == null ? 0 : Math.min(n, cap);
    }

    /** "News 9/17", or "News done, switch to Swipe game" once News counts its share. */
    public String text() {
        return switchTo != null ? label + " done, switch to " + switchTo
                : label + " " + counted + "/" + cap;
    }
}
