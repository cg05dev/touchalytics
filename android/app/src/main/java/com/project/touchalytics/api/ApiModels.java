package com.project.touchalytics.api;

import com.google.gson.Gson;
import com.google.gson.JsonObject;

import java.io.IOException;

import okhttp3.ResponseBody;

/** Request and response bodies of api/openapi.yaml that the app uses. Field names are the contract's. */
public final class ApiModels {
    private ApiModels() {
    }

    /** POST /users body. */
    public static final class UserRegistration {
        public final int userId;

        public UserRegistration(int userId) {
            this.userId = userId;
        }
    }

    /** POST /users response. */
    public static final class User {
        public int userId;
        public String registeredAt;
    }

    /** GET /users/{userId}/count response. The app derives its mode from this (Req 4.4.3). */
    public static final class StrokeCount {
        public int userId;
        public int count;
        public int required;
        /** D14; null from a server that predates it. */
        public Integer perUseCaseMax;
        public java.util.Map<String, Integer> byUseCase;
    }

    /** POST /users/{userId}/strokes response. */
    public static final class StrokeCreated {
        public long strokeId;
        public String clientStrokeId;
    }

    /** POST /authenticate/{userId} response. */
    public static final class AuthenticationResult {
        public boolean match;
        public int modelVersion;
    }

    /** The contract's Error body. */
    public static final class ApiError {
        public String error;
        public String message;
        public String field;

        /** "400 VALIDATION_ERROR: features.startX: ..." from a failed response, for display. */
        public static String describe(int status, ResponseBody body) {
            String text = "HTTP " + status;
            if (body == null) {
                return text;
            }
            try {
                ApiError e = new Gson().fromJson(body.string(), ApiError.class);
                if (e != null && e.error != null) {
                    text = status + " " + e.error + (e.message == null ? "" : ": " + e.message);
                }
            } catch (IOException | RuntimeException ignored) {
                // not a contract error body; keep the status alone
            }
            return text.length() > 200 ? text.substring(0, 200) : text;
        }
    }

    /** POST /authenticate/{userId} body: the features plus the replay fields (SDD 9.1). */
    public static JsonObject authenticationRequest(JsonObject features, String clientStrokeId,
                                                   String sessionTag, long clientSequence) {
        return authenticationRequest(features, clientStrokeId, sessionTag, clientSequence, null);
    }

    /** @param swiperLabel who is swiping, in evaluation sessions only; null omits it */
    public static JsonObject authenticationRequest(JsonObject features, String clientStrokeId,
                                                   String sessionTag, long clientSequence, String swiperLabel) {
        JsonObject body = new JsonObject();
        body.add("features", features);
        body.addProperty("clientStrokeId", clientStrokeId);
        body.addProperty("sessionTag", sessionTag);
        body.addProperty("clientSequence", clientSequence);
        if (swiperLabel != null && !swiperLabel.isEmpty()) {
            body.addProperty("swiperLabel", swiperLabel);
        }
        return body;
    }
}
