package com.project.touchalytics.queue;

import androidx.annotation.NonNull;
import androidx.room.ColumnInfo;
import androidx.room.Entity;
import androidx.room.Index;
import androidx.room.PrimaryKey;

/**
 * One accepted stroke waiting for upload (SDD 5.1). Every stroke goes through this table, online
 * or not, so uploads always happen in capture order (Req 4.4.4.1). The row is deleted only after
 * the service confirms the stroke is stored (Req 4.4.4.2).
 *
 * <p>A lock report (D13) uses the same table, so it is sent only after its session's strokes.
 * Its {@code clientStrokeId} column holds the clientLockId.
 */
@Entity(tableName = "stroke_queue", indices = {@Index(value = "client_stroke_id", unique = true)})
public class QueuedStroke {
    public static final int PENDING = 0;
    public static final int FAILED = 1;  // the service rejected it (400); kept and shown, never retried
    public static final int KIND_STROKE = 0;  // POST /users/{id}/strokes
    public static final int KIND_LOCK = 1;    // POST /users/{id}/locks (D13)

    /** Capture order: rows are uploaded by ascending seq. */
    @PrimaryKey(autoGenerate = true)
    public long seq;

    @NonNull
    @ColumnInfo(name = "client_stroke_id")
    public String clientStrokeId = "";

    @ColumnInfo(name = "user_id")
    public int userId;

    /** The StrokeInput JSON exactly as it will be sent. */
    @NonNull
    @ColumnInfo(name = "payload")
    public String payload = "";

    @ColumnInfo(name = "state")
    public int state = PENDING;

    @ColumnInfo(name = "kind", defaultValue = "0")
    public int kind = KIND_STROKE;

    @ColumnInfo(name = "failure")
    public String failure;

    @ColumnInfo(name = "created_at_ms")
    public long createdAtMs;
}
