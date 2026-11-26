package com.project.touchalytics.queue;

import android.content.Context;

import androidx.room.Database;
import androidx.room.Room;
import androidx.room.RoomDatabase;

/** The on-device database: the upload queue and the cached server count (Req 4.4.4, 4.4.5). */
@Database(entities = {QueuedStroke.class, ServerCount.class}, version = 1, exportSchema = false)
public abstract class AppDatabase extends RoomDatabase {
    private static volatile AppDatabase instance;

    public abstract StrokeQueueDao queue();

    public static AppDatabase get(Context context) {
        if (instance == null) {
            synchronized (AppDatabase.class) {
                if (instance == null) {
                    instance = Room.databaseBuilder(context.getApplicationContext(), AppDatabase.class,
                            "touchalytics.db").build();
                }
            }
        }
        return instance;
    }
}
