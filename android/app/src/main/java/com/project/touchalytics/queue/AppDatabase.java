package com.project.touchalytics.queue;

import android.content.Context;

import androidx.room.Database;
import androidx.room.Room;
import androidx.room.RoomDatabase;
import androidx.room.migration.Migration;
import androidx.sqlite.db.SupportSQLiteDatabase;

/** The on-device database: the upload queue and the cached server count (Req 4.4.4, 4.4.5). */
@Database(entities = {QueuedStroke.class, ServerCount.class}, version = 3, exportSchema = false)
public abstract class AppDatabase extends RoomDatabase {
    private static volatile AppDatabase instance;

    /** 1 → 2: lock reports share the queue (D13). Queued strokes are kept. */
    static final Migration MIGRATION_1_2 = new Migration(1, 2) {
        @Override
        public void migrate(SupportSQLiteDatabase db) {
            db.execSQL("ALTER TABLE stroke_queue ADD COLUMN kind INTEGER NOT NULL DEFAULT 0");
        }
    };

    /** 2 → 3: the cached count keeps the per-use-case counts (D14). Queued strokes are kept. */
    static final Migration MIGRATION_2_3 = new Migration(2, 3) {
        @Override
        public void migrate(SupportSQLiteDatabase db) {
            db.execSQL("ALTER TABLE server_count ADD COLUMN per_use_case_max INTEGER NOT NULL DEFAULT 0");
            db.execSQL("ALTER TABLE server_count ADD COLUMN by_use_case TEXT");
        }
    };

    public abstract StrokeQueueDao queue();

    public static AppDatabase get(Context context) {
        if (instance == null) {
            synchronized (AppDatabase.class) {
                if (instance == null) {
                    instance = Room.databaseBuilder(context.getApplicationContext(), AppDatabase.class,
                            "touchalytics.db").addMigrations(MIGRATION_1_2, MIGRATION_2_3).build();
                }
            }
        }
        return instance;
    }
}
