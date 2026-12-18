package com.calldetails.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The launcher screen. Signs in once against the allowlist and then gets out of
 * the way: every later launch goes straight to the main screen.
 */
public class LoginActivity extends Activity {

    private EditText editServer;
    private static final String DEFAULT_SERVER = "https://call-details-app.vercel.app";

    private EditText editPhone;
    private EditText editPin;
    private Button btnSignIn;
    private TextView txtStatus;

    private ExecutorService exec;
    private final Handler main = new Handler(Looper.getMainLooper());
    private boolean busy;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        Session session = Session.load(this);
        if (session.isSignedIn()) {
            goToMain();
            return;
        }

        setContentView(R.layout.activity_login);
        exec = Executors.newSingleThreadExecutor();

        editServer = (EditText) findViewById(R.id.editServer);
        editPhone = (EditText) findViewById(R.id.editPhone);
        editPin = (EditText) findViewById(R.id.editPin);
        btnSignIn = (Button) findViewById(R.id.btnSignIn);
        txtStatus = (TextView) findViewById(R.id.txtLoginStatus);

        editServer.setText(SimInfo.notEmpty(session.serverUrl)
                ? session.serverUrl : DEFAULT_SERVER);
        editPhone.setText(session.phoneNumber);

        btnSignIn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                signIn();
            }
        });
    }

    @Override
    protected void onDestroy() {
        if (exec != null) {
            exec.shutdownNow();
        }
        super.onDestroy();
    }

    private void showError(String message) {
        txtStatus.setText(message);
        txtStatus.setVisibility(View.VISIBLE);
    }

    private void signIn() {
        if (busy) {
            return;
        }
        final String server = Session.normaliseServerUrl(editServer.getText().toString());
        String digits = Dialer.clean(editPhone.getText().toString()).replace("+", "");
        final String phone = digits.length() > 10 ? digits.substring(digits.length() - 10) : digits;
        final String pin = editPin.getText().toString().trim();

        if (!SimInfo.notEmpty(server)) {
            showError("Enter the server address.");
            return;
        }
        if (phone.length() != 10) {
            showError("Enter your 10 digit mobile number.");
            return;
        }
        if (!pin.matches("\\d{4}")) {
            showError("Enter your 4 digit PIN.");
            return;
        }

        busy = true;
        btnSignIn.setEnabled(false);
        btnSignIn.setText(R.string.btn_signing_in);
        txtStatus.setVisibility(View.GONE);

        exec.execute(new Runnable() {
            public void run() {
                final ApiClient.LoginResult r =
                        ApiClient.loginPhone(server, phone, pin, Session.deviceLabel());
                main.post(new Runnable() {
                    public void run() {
                        busy = false;
                        if (isFinishing()) {
                            return;
                        }
                        btnSignIn.setEnabled(true);
                        btnSignIn.setText(R.string.btn_sign_in);
                        if (!r.ok) {
                            showError(r.message);
                            return;
                        }
                        Session s = new Session();
                        s.serverUrl = server;
                        s.token = r.token;
                        s.email = r.email;
                        s.name = r.name;
                        s.agentId = r.agentId;
                        s.phoneNumber = SimInfo.notEmpty(r.phoneNumber) ? r.phoneNumber : phone;
                        s.save(LoginActivity.this);
                        goToMain();
                    }
                });
            }
        });
    }

    private void goToMain() {
        startActivity(new Intent(this, MainActivity.class));
        finish();
    }
}
