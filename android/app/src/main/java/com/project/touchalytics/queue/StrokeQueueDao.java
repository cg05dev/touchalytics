package com.project.touchalytics.queue;

import androidx.lifecycle.LiveData;
import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.Query;

@Dao
public interface StrokeQueueDao {

    @Insert
    long insert(QueuedStroke stroke);

    /** The next stroke to upload: the oldest pending one, of any user. */
    @Query("SELECT * FROM stroke_queue WHERE state = 0 ORDER BY seq LIMIT 1")
    QueuedStroke oldestPending();

    @Query("DELETE FROM stroke_queue WHERE seq = :seq")
    void delete(long seq);

    @Query("UPDATE stroke_queue SET state = 1, failure = :failure WHERE seq = :seq")
    void markFailed(long seq, String failure);

    @Query("SELECT COUNT(*) FROM stroke_queue WHERE user_id = :userId AND state = 0")
    LiveData<Integer> pendingCount(int userId);

    @Query("SELECT COUNT(*) FROM stroke_queue WHERE user_id = :userId AND state = 1")
    LiveData<Integer> failedCount(int userId);

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    void saveCount(ServerCount count);

    @Query("SELECT * FROM server_count WHERE user_id = :userId")
    LiveData<ServerCount> serverCount(int userId);
}
