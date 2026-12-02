package com.project.touchalytics.queue;

import androidx.room.ColumnInfo;
import androidx.room.Entity;
import androidx.room.Ignore;
import androidx.room.PrimaryKey;

import com.project.touchalytics.api.ApiModels;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * The last stroke count the service reported for a user (Req 4.4.1.2, 4.4.3). It is a cache of
 * the server's number, refreshed at login and after each upload, so the status strip can observe
 * it; the app never counts strokes itself.
 */
@Entity(tableName = "server_count")
public class ServerCount {
    @PrimaryKey
    @ColumnInfo(name = "user_id")
    public int userId;

    @ColumnInfo(name = "count")
    public int count;

    @ColumnInfo(name = "required")
    public int required;

    @ColumnInfo(name = "fetched_at_ms")
    public long fetchedAtMs;

    /** The most strokes one use case counts toward {@code required} (D14); 0 if not sent. */
    @ColumnInfo(name = "per_use_case_max", defaultValue = "0")
    public int perUseCaseMax;

    /** Usable strokes per use case as "news=25,swipe-game=9"; null if not sent (D14). */
    @ColumnInfo(name = "by_use_case")
    public String byUseCase;

    public ServerCount() {
    }

    @Ignore
    public ServerCount(int userId, int count, int required, long fetchedAtMs) {
        this.userId = userId;
        this.count = count;
        this.required = required;
        this.fetchedAtMs = fetchedAtMs;
    }

    /** The cache row for a {@code GET /count} response. */
    public static ServerCount from(int userId, ApiModels.StrokeCount body, long fetchedAtMs) {
        ServerCount c = new ServerCount(userId, body.count, body.required, fetchedAtMs);
        c.perUseCaseMax = body.perUseCaseMax == null ? 0 : body.perUseCaseMax;
        c.byUseCase = encode(body.byUseCase);
        return c;
    }

    /** Use case names never hold '=' or ',' (Req 2.4.4.1), so a plain list is enough. */
    static String encode(Map<String, Integer> counts) {
        if (counts == null) {
            return null;
        }
        StringBuilder s = new StringBuilder();
        for (Map.Entry<String, Integer> e : counts.entrySet()) {
            if (s.length() > 0) {
                s.append(',');
            }
            s.append(e.getKey()).append('=').append(e.getValue());
        }
        return s.toString();
    }

    public static Map<String, Integer> decode(String encoded) {
        if (encoded == null || encoded.isEmpty()) {
            return null;
        }
        Map<String, Integer> counts = new LinkedHashMap<>();
        for (String part : encoded.split(",")) {
            int eq = part.indexOf('=');
            if (eq > 0) {
                try {
                    counts.put(part.substring(0, eq), Integer.parseInt(part.substring(eq + 1)));
                } catch (NumberFormatException ignored) {
                    // a corrupt cache entry: skip it; the next count refresh replaces the row
                }
            }
        }
        return counts.isEmpty() ? null : counts;
    }
}
