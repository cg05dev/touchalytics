package com.project.touchalytics.session;

import android.content.Context;
import android.content.SharedPreferences;

/** Keeps K and N on the device, so a debug-screen change survives restarts (Req 8.4.4). */
public final class AuthPolicyStore {
    private static final String PREFS = "auth_policy";
    private final SharedPreferences prefs;

    public AuthPolicyStore(Context context) {
        prefs = context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public AuthPolicy load() {
        int k = prefs.getInt("k", AuthPolicy.DEFAULT_K);
        int n = prefs.getInt("n", AuthPolicy.DEFAULT_N);
        return AuthPolicy.validate(k, n) == null ? new AuthPolicy(k, n) : AuthPolicy.defaults();
    }

    public void save(AuthPolicy policy) {
        prefs.edit().putInt("k", policy.k).putInt("n", policy.n).apply();
    }
}
