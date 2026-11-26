package com.project.touchalytics.queue;

import androidx.room.ColumnInfo;
import androidx.room.Entity;
import androidx.room.Ignore;
import androidx.room.PrimaryKey;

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

    public ServerCount() {
    }

    @Ignore
    public ServerCount(int userId, int count, int required, long fetchedAtMs) {
        this.userId = userId;
        this.count = count;
        this.required = required;
        this.fetchedAtMs = fetchedAtMs;
    }
}
