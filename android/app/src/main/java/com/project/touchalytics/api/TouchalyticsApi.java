package com.project.touchalytics.api;

import com.google.gson.JsonObject;

import okhttp3.RequestBody;
import okhttp3.ResponseBody;
import retrofit2.Call;
import retrofit2.http.Body;
import retrofit2.http.GET;
import retrofit2.http.POST;
import retrofit2.http.Path;

/**
 * The web service endpoints the app calls (api/openapi.yaml). Paths are relative so a base URL
 * with a path prefix still works. There is no client authentication (docs/decisions.md D10).
 */
public interface TouchalyticsApi {

    /** Register at every login: 201 the first time, 200 afterwards (Req 4.4.1.1). */
    @POST("users")
    Call<ApiModels.User> registerUser(@Body ApiModels.UserRegistration body);

    /** Stored Phase 2 stroke count and the enrollment threshold (Req 4.4.3). */
    @GET("users/{userId}/count")
    Call<ApiModels.StrokeCount> strokeCount(@Path("userId") int userId);

    /**
     * Upload one queued stroke. The body is the StrokeInput JSON stored in the queue, sent as is,
     * so a retry sends exactly the same bytes and the same clientStrokeId (Req 4.4.4.2).
     */
    @POST("users/{userId}/strokes")
    Call<ResponseBody> insertStroke(@Path("userId") int userId, @Body RequestBody strokeInput);

    /** A session lock: the strokes in its window are kept but not trained on (D13). */
    @POST("users/{userId}/locks")
    Call<ResponseBody> reportLock(@Path("userId") int userId, @Body RequestBody lockReport);

    /** Verification (Req 4.3.2): does this stroke match the logged-in user? */
    @POST("authenticate/{userId}")
    Call<ApiModels.AuthenticationResult> authenticate(@Path("userId") int userId, @Body JsonObject request);
}
