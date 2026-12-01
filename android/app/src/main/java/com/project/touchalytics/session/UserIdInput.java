package com.project.touchalytics.session;

/** The device-side user ID check (Req 4.4.1): empty, zero, negative and non-numeric IDs never reach the network. */
public final class UserIdInput {
    /** The parsed ID, or 0 with {@link #error} set. */
    public final int userId;
    public final String error;

    private UserIdInput(int userId, String error) {
        this.userId = userId;
        this.error = error;
    }

    public boolean isValid() {
        return error == null;
    }

    public static UserIdInput parse(String text) {
        String s = text == null ? "" : text.trim();
        if (s.isEmpty()) {
            return new UserIdInput(0, "User ID cannot be empty");
        }
        if (!s.matches("[0-9]+")) {
            return new UserIdInput(0, "User ID must be a whole number");
        }
        int id;
        try {
            id = Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return new UserIdInput(0, "User ID is too large");
        }
        if (id <= 0) {
            return new UserIdInput(0, "User ID must be a positive number");
        }
        return new UserIdInput(id, null);
    }
}
