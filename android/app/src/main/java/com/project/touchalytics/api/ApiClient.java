package com.project.touchalytics.api;

import com.project.touchalytics.BuildConfig;

import java.util.concurrent.TimeUnit;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.RequestBody;
import retrofit2.Retrofit;
import retrofit2.converter.gson.GsonConverterFactory;

/** The one Retrofit client. Base URL from the build (see app/build.gradle.kts). */
public final class ApiClient {
    public static final MediaType JSON = MediaType.get("application/json; charset=utf-8");

    private static volatile TouchalyticsApi api;

    private ApiClient() {
    }

    public static TouchalyticsApi api() {
        if (api == null) {
            synchronized (ApiClient.class) {
                if (api == null) {
                    OkHttpClient http = new OkHttpClient.Builder()
                            .connectTimeout(5, TimeUnit.SECONDS)
                            .readTimeout(15, TimeUnit.SECONDS)  // the first verification may wait for a refit
                            .build();
                    api = new Retrofit.Builder()
                            .baseUrl(BuildConfig.SERVER_BASE_URL)
                            .client(http)
                            .addConverterFactory(GsonConverterFactory.create())
                            .build()
                            .create(TouchalyticsApi.class);
                }
            }
        }
        return api;
    }

    public static RequestBody json(String body) {
        return RequestBody.create(JSON, body);
    }

    public static String baseUrl() {
        return BuildConfig.SERVER_BASE_URL;
    }
}
