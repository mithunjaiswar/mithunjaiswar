package com.calldetails.app;

import android.util.Log;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Talks to the backend. HttpURLConnection and org.json only, so the app keeps its
 * zero dependency build.
 */
public final class ApiClient {

    private static final String TAG = "ApiClient";
    private static final int CONNECT_TIMEOUT_MS = 20000;
    private static final int READ_TIMEOUT_MS = 60000;

    private ApiClient() {
    }

    public static class LoginResult {
        public boolean ok;
        public boolean notAllowed;
        public String token = "";
        public String email = "";
        public String name = "";
        public String agentId = "";
        public String phoneNumber = "";
        public String message = "";
    }

    public static class UploadResult {
        public boolean ok;
        /** True when the token is dead and the user has to sign in again. */
        public boolean unauthorised;
        public int accepted;
        public String message = "";
    }

    // ------------------------------------------------------------------ login

    public static LoginResult login(String serverUrl, String email, String password,
                                    String device) {
        LoginResult out = new LoginResult();
        HttpURLConnection c = null;
        try {
            URL url = new URL(serverUrl + "/api/auth/login");
            c = open(url, "POST");
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            writeBody(c, CallJson.loginBody(email, password, device));

            int status = c.getResponseCode();
            String body = readAll(status >= 400 ? c.getErrorStream() : c.getInputStream());
            if (status >= 200 && status < 300) {
                JSONObject o = new JSONObject(body);
                out.ok = true;
                out.token = o.optString("token", "");
                JSONObject u = o.optJSONObject("user");
                if (u != null) {
                    out.email = u.optString("email", email);
                    out.name = u.optString("name", "");
                    out.agentId = u.optString("agent_id", "");
                    out.phoneNumber = u.optString("phone_number", "");
                }
                if (!SimInfo.notEmpty(out.token)) {
                    out.ok = false;
                    out.message = "The server did not return a sign-in token.";
                }
                return out;
            }
            out.notAllowed = status == 403;
            out.message = messageFrom(status, body);
            return out;
        } catch (java.net.UnknownHostException e) {
            out.message = "Cannot reach the server. Check the address and your connection.";
            return out;
        } catch (java.net.SocketTimeoutException e) {
            out.message = "The server took too long to respond.";
            return out;
        } catch (Throwable t) {
            Log.w(TAG, "login failed", t);
            out.message = t.getMessage() == null ? t.toString() : t.getMessage();
            return out;
        } finally {
            disconnect(c);
        }
    }

    // ----------------------------------------------------------------- upload

    public static UploadResult uploadBatch(String serverUrl, String token, String jsonBody) {
        UploadResult out = new UploadResult();
        HttpURLConnection c = null;
        try {
            URL url = new URL(serverUrl + "/api/calls");
            c = open(url, "POST");
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            c.setRequestProperty("Authorization", "Bearer " + token);
            writeBody(c, jsonBody);

            int status = c.getResponseCode();
            String body = readAll(status >= 400 ? c.getErrorStream() : c.getInputStream());
            if (status >= 200 && status < 300) {
                JSONObject o = new JSONObject(body);
                out.ok = true;
                out.accepted = o.optInt("accepted", 0);
                int rejected = o.optInt("rejected", 0);
                if (rejected > 0) {
                    out.message = rejected + " row(s) were rejected by the server.";
                }
                return out;
            }
            out.unauthorised = status == 401;
            out.message = messageFrom(status, body);
            return out;
        } catch (java.net.UnknownHostException e) {
            out.message = "No internet connection.";
            return out;
        } catch (java.net.SocketTimeoutException e) {
            out.message = "The server took too long to respond.";
            return out;
        } catch (Throwable t) {
            Log.w(TAG, "upload failed", t);
            out.message = t.getMessage() == null ? t.toString() : t.getMessage();
            return out;
        } finally {
            disconnect(c);
        }
    }

    // ----------------------------------------------------------------- shared

    private static HttpURLConnection open(URL url, String method) throws Exception {
        HttpURLConnection c = (HttpURLConnection) url.openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(CONNECT_TIMEOUT_MS);
        c.setReadTimeout(READ_TIMEOUT_MS);
        c.setDoOutput(true);
        return c;
    }

    private static void writeBody(HttpURLConnection c, String body) throws Exception {
        byte[] bytes = body.getBytes("UTF-8");
        c.setFixedLengthStreamingMode(bytes.length);
        OutputStream os = c.getOutputStream();
        os.write(bytes);
        os.flush();
        os.close();
    }

    /** Prefers the server's own wording, falling back to something actionable. */
    static String messageFrom(int status, String body) {
        String fromServer = "";
        try {
            if (body != null && body.trim().startsWith("{")) {
                fromServer = new JSONObject(body).optString("message", "");
            }
        } catch (Throwable ignored) {
            // fall through to the generic text
        }
        if (SimInfo.notEmpty(fromServer)) {
            return fromServer;
        }
        switch (status) {
            case 401:
                return "Your sign-in has expired. Sign in again.";
            case 403:
                return "That email is not on the access list.";
            case 404:
                return "Server address not found (404). Check the URL.";
            case 413:
                return "That batch was too large for the server.";
            default:
                if (status >= 500) {
                    return "The server had a problem (" + status + "). Try again shortly.";
                }
                return "Request failed (" + status + ").";
        }
    }

    private static String readAll(InputStream in) {
        if (in == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        BufferedReader r = null;
        try {
            r = new BufferedReader(new InputStreamReader(in, "UTF-8"));
            String line;
            while ((line = r.readLine()) != null && sb.length() < 4000) {
                sb.append(line);
            }
        } catch (Throwable ignored) {
            // the status code carries the useful part
        } finally {
            try {
                if (r != null) {
                    r.close();
                } else {
                    in.close();
                }
            } catch (Throwable ignored) {
                // nothing useful to do
            }
        }
        return sb.toString();
    }

    private static void disconnect(HttpURLConnection c) {
        if (c != null) {
            try {
                c.disconnect();
            } catch (Throwable ignored) {
                // nothing useful to do
            }
        }
    }
}
