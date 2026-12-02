package com.project.touchalytics.queue;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import com.google.gson.Gson;
import com.project.touchalytics.api.ApiModels;

import org.junit.Test;

import java.util.Map;

/** The cached count keeps the server's per-use-case counts (D14). */
public class ServerCountTest {
    @Test
    public void aCountResponseRoundTripsThroughTheCache() {
        ApiModels.StrokeCount body = new Gson().fromJson("{\"userId\":12,\"count\":36,\"required\":50,"
                + "\"perUseCaseMax\":25,\"byUseCase\":{\"news\":30,\"swipe-game\":11}}",
                ApiModels.StrokeCount.class);
        ServerCount c = ServerCount.from(12, body, 1L);
        assertEquals(25, c.perUseCaseMax);
        Map<String, Integer> m = ServerCount.decode(c.byUseCase);
        assertEquals(Integer.valueOf(30), m.get("news"));
        assertEquals(2, m.size());
    }

    @Test
    public void anOlderServerLeavesTheNewFieldsEmpty() {
        ServerCount c = ServerCount.from(12, new Gson().fromJson("{\"userId\":12,\"count\":3,\"required\":50}",
                ApiModels.StrokeCount.class), 1L);
        assertEquals(0, c.perUseCaseMax);
        assertNull(ServerCount.decode(c.byUseCase));
        assertNull(ServerCount.decode("garbage"));
    }
}
