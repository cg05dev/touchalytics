package com.project.touchalytics.usecase;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Every registered use case, in selector order (SDD 3.2). The first is the default. */
public final class UseCaseRegistry {
    public static final List<UseCase> ALL = Collections.unmodifiableList(Arrays.asList(
            new NewsUseCase(),
            new SwipeGameUseCase()));  // image comparison dropped (docs/decisions.md D15)

    private UseCaseRegistry() {
    }

    public static int indexOf(String name) {
        for (int i = 0; i < ALL.size(); i++) {
            if (ALL.get(i).name().equals(name)) {
                return i;
            }
        }
        return 0;
    }
}
