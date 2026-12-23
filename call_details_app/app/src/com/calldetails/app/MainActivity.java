package com.calldetails.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedWriter;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {

    private static final int REQ_PERMS = 100;
    private static final int REQ_CREATE_DOC = 200;
    private static final int REQ_CALL = 101;
    private static final int REQ_TRACK = 102;
    private static final int REQ_DESK = 103;
    private static final int PREVIEW_ROWS = 10;
    private static final String PREFS = "call_details_prefs";

    // Positions in the date dropdown.
    private static final int RANGE_TODAY = 0;
    private static final int RANGE_PICK = 1;

    private LinearLayout cardPermission;
    private LinearLayout cardPending;
    private TextView txtPermBody;
    private TextView txtPending;
    private LinearLayout rowRange;
    private TextView txtCount;
    private TextView txtBreakdown;
    private TextView txtPreview;
    private TextView lblSim;
    private Button btnPermission;
    private Button btnExport;
    private Button btnUpload;
    private Spinner spinnerRange;
    private Spinner spinnerFrom;
    private Spinner spinnerTo;
    private Spinner spinnerSim;
    private TextView btnProfile;
    private TextView txtHeaderSub;
    private LinearLayout cardUpdate;
    private TextView txtUpdate;
    private Button btnUpdate;
    /** The newer version on the server, while there is one. */
    private UpdateInfo update;
    private boolean updating;
    private boolean meRefreshing;
    private AlertDialog profileDialog;
    /**
     * v5.1: the main screen is just tracking, calling and today's numbers. The
     * date picker, preview, Upload and Export live on a second copy of this
     * screen, opened from the profile menu ("Upload old data"), for calls made
     * before tracking was switched on.
     */
    static final String EXTRA_OLD_DATA = "old_data";
    private boolean oldData;
    /** True while the tracking permission prompt is open: no warnings then. */
    private boolean askingPerms;
    private Switch switchTrack;
    private Switch switchDesk;
    private TextView txtDesk;
    private TextView txtTrack;
    private int txtTrackColor;
    private EditText editDial;
    private Spinner spinnerCallSim;
    private TextView lblCallFrom;
    private Button btnCall;
    private Button btnIncoming;
    private List<Dialer.Sim> callSims = new ArrayList<Dialer.Sim>();
    /** A number waiting for the call permission to be granted. */
    private String pendingDial;
    private boolean trackSyncing;
    /** A connected app call still waiting for its disposition (v5.3). */
    private CallRecord pendingDispo;
    private AlertDialog dispoDialog;
    private boolean dispoChecking;

    /** Everything the current date range returned. */
    private final List<CallRecord> loaded = new ArrayList<CallRecord>();
    /** What survives the SIM filter, and what actually gets exported. */
    private final List<CallRecord> visible = new ArrayList<CallRecord>();

    private List<SimInfo> sims = new ArrayList<SimInfo>();
    private final Profile profile = new Profile();
    private Session session;
    private String line1 = "";

    private int rangePos = RANGE_TODAY;
    /**
     * The picked range, as positions in the From and To dropdowns. Those list
     * the seven days oldest first, so the default is the whole week.
     */
    private int fromIdx = 0;
    private int toIdx = Days.WINDOW - 1;
    /** A date changed while the log was being read; read again when it is done. */
    private boolean reloadQueued;
    /** The day the dropdown labels were built for, to notice midnight passing. */
    private String rangeBuiltFor = "";
    private int lastSkipped;
    private boolean simReady;
    private boolean busy;
    private boolean simsLoaded;

    private ExecutorService exec;
    private final Handler main = new Handler(Looper.getMainLooper());

    // ------------------------------------------------------------- lifecycle

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // The app is sign-in first. Anything that reaches this screen without a
        // session - a stale shortcut, a revoked device - goes back to login.
        session = Session.load(this);
        if (!session.isSignedIn()) {
            startActivity(new Intent(this, LoginActivity.class));
            finish();
            return;
        }

        oldData = getIntent().getBooleanExtra(EXTRA_OLD_DATA, false);
        setContentView(R.layout.activity_main);
        exec = Executors.newSingleThreadExecutor();

        cardPermission = (LinearLayout) findViewById(R.id.cardPermission);
        txtPermBody = (TextView) findViewById(R.id.txtPermBody);
        cardPending = (LinearLayout) findViewById(R.id.cardPending);
        txtPending = (TextView) findViewById(R.id.txtPending);
        rowRange = (LinearLayout) findViewById(R.id.rowRange);
        txtCount = (TextView) findViewById(R.id.txtCount);
        txtBreakdown = (TextView) findViewById(R.id.txtBreakdown);
        txtPreview = (TextView) findViewById(R.id.txtPreview);
        lblSim = (TextView) findViewById(R.id.lblSim);
        btnPermission = (Button) findViewById(R.id.btnPermission);
        btnExport = (Button) findViewById(R.id.btnExport);
        btnUpload = (Button) findViewById(R.id.btnUpload);
        spinnerRange = (Spinner) findViewById(R.id.spinnerRange);
        spinnerFrom = (Spinner) findViewById(R.id.spinnerFrom);
        spinnerTo = (Spinner) findViewById(R.id.spinnerTo);
        spinnerSim = (Spinner) findViewById(R.id.spinnerSim);
        btnProfile = (TextView) findViewById(R.id.btnProfile);
        txtHeaderSub = (TextView) findViewById(R.id.txtHeaderSub);
        cardUpdate = (LinearLayout) findViewById(R.id.cardUpdate);
        txtUpdate = (TextView) findViewById(R.id.txtUpdate);
        btnUpdate = (Button) findViewById(R.id.btnUpdate);
        switchTrack = (Switch) findViewById(R.id.switchTrack);
        switchDesk = (Switch) findViewById(R.id.switchDesk);
        txtDesk = (TextView) findViewById(R.id.txtDesk);
        txtTrack = (TextView) findViewById(R.id.txtTrack);
        txtTrackColor = txtTrack.getCurrentTextColor();
        editDial = (EditText) findViewById(R.id.editDial);
        spinnerCallSim = (Spinner) findViewById(R.id.spinnerCallSim);
        lblCallFrom = (TextView) findViewById(R.id.lblCallFrom);
        btnCall = (Button) findViewById(R.id.btnCall);
        btnIncoming = (Button) findViewById(R.id.btnIncoming);
        setupDialer();

        buildRangeSpinner();
        spinnerRange.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> a, View v, int pos, long id) {
                // Also fires when the adapter is set; only a real change counts.
                if (pos == rangePos) {
                    return;
                }
                rangePos = pos;
                showRangeRow();
                reload();
            }

            public void onNothingSelected(AdapterView<?> a) {
            }
        });

        spinnerFrom.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> a, View v, int pos, long id) {
                if (pos == fromIdx) {
                    return;
                }
                fromIdx = pos;
                if (toIdx < fromIdx) {
                    // A range cannot end before it starts: drag the end along.
                    toIdx = fromIdx;
                    spinnerTo.setSelection(toIdx);
                }
                reload();
            }

            public void onNothingSelected(AdapterView<?> a) {
            }
        });

        spinnerTo.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> a, View v, int pos, long id) {
                if (pos == toIdx) {
                    return;
                }
                toIdx = pos;
                if (fromIdx > toIdx) {
                    fromIdx = toIdx;
                    spinnerFrom.setSelection(fromIdx);
                }
                reload();
            }

            public void onNothingSelected(AdapterView<?> a) {
            }
        });

        spinnerSim.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            public void onItemSelected(AdapterView<?> a, View v, int pos, long id) {
                if (!simReady) {
                    simReady = true;
                    return;
                }
                applySimFilter();
            }

            public void onNothingSelected(AdapterView<?> a) {
            }
        });

        btnProfile.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                showProfileDialog();
            }
        });
        findViewById(R.id.btnWeek).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                startActivity(new Intent(MainActivity.this, PerformanceActivity.class));
            }
        });
        btnUpdate.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                startUpdate();
            }
        });
        btnPermission.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                onPermissionButton();
            }
        });
        btnExport.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                startExport();
            }
        });
        btnUpload.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                startUpload();
            }
        });
        loadProfile();
        applyMode();
        setSimSpinner(new ArrayList<SimInfo>());
        // The automatic 8 pm upload is switched off for now: one phone can carry
        // several SIMs, and it sent all of them. Anything a previous version
        // queued is cancelled; restore the line below to bring it back.
        AutoUploadService.cancelAll(this);
        // AutoUploadService.ensureScheduled(this);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!Days.key(System.currentTimeMillis(), TimeZone.getDefault()).equals(rangeBuiltFor)) {
            // Left open past midnight: "Today" is a different day, and a picked
            // range may have slipped out of the seven day window.
            rangePos = RANGE_TODAY;
            fromIdx = 0;
            toIdx = Days.WINDOW - 1;
            buildRangeSpinner();
            showRangeRow();
        }
        refreshPermissionUi();
        refreshPendingBanner();
        checkDisposition(true);
        if (!busy) {
            reload();
        }
        loadCallSims();
        refreshTrackUi(null);
        if (!oldData && DeskCalls.isOn(this)) {
            // Started from here because Android 12+ will not start it from the background.
            DeskCallService.start(this);
        }
        refreshDeskUi();
        if (Tracking.isOn(this) && !askingPerms && !Tracking.recSetupSeen(this)) {
            // Agents who switched tracking on before v5.5 see the setup screen once too.
            showRecordingSetup(false);
        }
        if (Tracking.isOn(this)) {
            AutoUploadService.scheduleTracking(this);
            // ON means everything is automatic: if a permission was taken away
            // in Settings, ask again here instead of telling the user to toggle.
            if (!oldData && !askingPerms && !(hasCallLogPermission() && hasPhonePermission())) {
                askTrackingPermissions();
            }
        }
        syncTracked();
        if (oldData) {
            return;
        }
        refreshHeader();
        refreshMe();
        showUpdate(UpdateChecker.cached(this));
        if (UpdateChecker.due(this)) {
            checkForUpdate(false);
        }
    }

    /** Shows only what belongs on this screen. */
    private void applyMode() {
        int main = oldData ? View.GONE : View.VISIBLE;
        int old = oldData ? View.VISIBLE : View.GONE;
        findViewById(R.id.cardDial).setVisibility(main);
        findViewById(R.id.btnWeek).setVisibility(main);
        findViewById(R.id.cardPreview).setVisibility(old);
        findViewById(R.id.barActions).setVisibility(old);
        findViewById(R.id.lblRange).setVisibility(old);
        spinnerRange.setVisibility(old);
        btnProfile.setVisibility(main);
        TextView back = (TextView) findViewById(R.id.btnBack);
        back.setVisibility(old);
        back.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                finish();
            }
        });
        ((TextView) findViewById(R.id.txtFiltersTitle)).setText(oldData
                ? R.string.filters_title : R.string.today_title);
        if (oldData) {
            ((TextView) findViewById(R.id.txtTitle)).setText(R.string.old_title);
            txtHeaderSub.setText(R.string.old_sub);
            // Today is already uploaded by tracking: start on a date range.
            rangePos = RANGE_PICK;
            spinnerRange.setSelection(RANGE_PICK);
            showRangeRow();
        }
    }

    private void openOldData() {
        startActivity(new Intent(this, MainActivity.class).putExtra(EXTRA_OLD_DATA, true));
    }

    // --------------------------------------------------- profile + updates

    /** Initials in the header chip, and the latest upload under the title. */
    private void refreshHeader() {
        btnProfile.setText(initials(session.name, session.agentId));
        MeCache me = MeCache.load(this);
        String last = me.lastUploadText();
        txtHeaderSub.setText(last.isEmpty() ? getString(R.string.header_sub)
                : "Last upload " + last);
    }

    static String initials(String name, String fallback) {
        String n = SimInfo.notEmpty(name) ? name.trim() : (fallback == null ? "" : fallback.trim());
        if (n.isEmpty()) {
            return "?";
        }
        String[] parts = n.split("[\\s._-]+");
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < parts.length && sb.length() < 2; i++) {
            if (!parts[i].isEmpty() && Character.isLetterOrDigit(parts[i].charAt(0))) {
                sb.append(Character.toUpperCase(parts[i].charAt(0)));
            }
        }
        return sb.length() == 0 ? "?" : sb.toString();
    }

    /** Pulls the agent's latest upload numbers from the server, then repaints. */
    private void refreshMe() {
        if (meRefreshing || session == null || !session.isSignedIn()) {
            return;
        }
        meRefreshing = true;
        final Context app = getApplicationContext();
        final Session s = session;
        new Thread(new Runnable() {
            public void run() {
                final boolean[] unauthorised = {false};
                MeCache.refresh(app, s, unauthorised);
                main.post(new Runnable() {
                    public void run() {
                        meRefreshing = false;
                        if (isFinishing()) {
                            return;
                        }
                        if (unauthorised[0]) {
                            backToLogin("Your sign-in expired. Please sign in again.");
                            return;
                        }
                        loadProfile();
                        refreshHeader();
                        if (profileDialog != null && profileDialog.isShowing()) {
                            fillProfile(profileDialog.findViewById(R.id.txtAvatar).getRootView());
                        }
                    }
                });
            }
        }, "me-refresh").start();
    }

    private void showUpdate(UpdateInfo u) {
        update = u;
        if (u == null) {
            cardUpdate.setVisibility(View.GONE);
            return;
        }
        String text = "Update available: v" + u.versionName;
        if (SimInfo.notEmpty(u.notes)) {
            text += "\n" + u.notes;
        }
        txtUpdate.setText(text);
        cardUpdate.setVisibility(View.VISIBLE);
    }

    private void checkForUpdate(final boolean userAsked) {
        final Context app = getApplicationContext();
        final String server = session.serverUrl;
        new Thread(new Runnable() {
            public void run() {
                final UpdateInfo u = UpdateChecker.check(app, server);
                main.post(new Runnable() {
                    public void run() {
                        if (isFinishing()) {
                            return;
                        }
                        showUpdate(u);
                        if (userAsked) {
                            Toast.makeText(MainActivity.this, u == null
                                    ? "You have the latest version."
                                    : "Version " + u.versionName + " is available.",
                                    Toast.LENGTH_SHORT).show();
                        }
                    }
                });
            }
        }, "update-check").start();
    }

    private void startUpdate() {
        if (updating || update == null) {
            return;
        }
        if (!UpdateChecker.canInstall(this)) {
            new AlertDialog.Builder(this)
                    .setTitle(R.string.update_title)
                    .setMessage(R.string.update_allow)
                    .setPositiveButton("Open settings", new DialogInterface.OnClickListener() {
                        public void onClick(DialogInterface d, int which) {
                            UpdateChecker.openInstallPermission(MainActivity.this);
                        }
                    })
                    .setNegativeButton(R.string.btn_cancel, null)
                    .show();
            return;
        }
        updating = true;
        btnUpdate.setEnabled(false);
        btnUpdate.setText("0%");
        final UpdateInfo u = update;
        final Context app = getApplicationContext();
        final String server = session.serverUrl;
        new Thread(new Runnable() {
            public void run() {
                java.io.File file = null;
                String error = null;
                try {
                    file = UpdateChecker.download(app, server, u, new UpdateChecker.Progress() {
                        public void at(final int pct) {
                            main.post(new Runnable() {
                                public void run() {
                                    btnUpdate.setText(pct + "%");
                                }
                            });
                        }
                    });
                } catch (Throwable t) {
                    error = t.getMessage() == null ? t.toString() : t.getMessage();
                }
                final java.io.File f = file;
                final String e = error;
                main.post(new Runnable() {
                    public void run() {
                        updating = false;
                        btnUpdate.setEnabled(true);
                        btnUpdate.setText(R.string.btn_update);
                        if (isFinishing()) {
                            return;
                        }
                        if (e != null) {
                            Toast.makeText(MainActivity.this, e, Toast.LENGTH_LONG).show();
                            return;
                        }
                        try {
                            UpdateChecker.install(MainActivity.this, f);
                        } catch (Throwable t) {
                            Toast.makeText(MainActivity.this, "Could not open the installer: "
                                    + t.getMessage(), Toast.LENGTH_LONG).show();
                        }
                    }
                });
            }
        }, "update-download").start();
    }

    // ------------------------------------------------------- call & track

    private void setupDialer() {
        switchTrack.setChecked(Tracking.isOn(this));
        switchTrack.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            public void onCheckedChanged(CompoundButton b, boolean on) {
                if (on == Tracking.isOn(MainActivity.this)) {
                    return;
                }
                Tracking.setOn(MainActivity.this, on);
                if (on) {
                    AutoUploadService.scheduleTracking(MainActivity.this);
                    askTrackingPermissions();
                    if (!askingPerms && !Tracking.recSetupSeen(MainActivity.this)) {
                        showRecordingSetup(false);
                    }
                    Toast.makeText(MainActivity.this, "Tracking ON", Toast.LENGTH_SHORT).show();
                } else {
                    Toast.makeText(MainActivity.this, "Tracking OFF", Toast.LENGTH_SHORT).show();
                    if (DeskCalls.isOn(MainActivity.this)) {
                        setDesk(false);
                    }
                }
                refreshTrackUi(null);
                // One last round for calls made before it was switched off.
                syncTracked();
            }
        });
        btnCall.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                placeCall();
            }
        });
        switchDesk.setChecked(DeskCalls.isOn(this));
        switchDesk.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            public void onCheckedChanged(CompoundButton b, boolean on) {
                if (on == DeskCalls.isOn(MainActivity.this)) {
                    return;
                }
                if (on) {
                    turnDeskOn();
                } else {
                    setDesk(false);
                }
            }
        });
        btnIncoming.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                showIncomingPicker();
            }
        });
    }

    // ------------------------------------------------------- desktop calls (v5.4)

    private String[] deskPermissionsMissing() {
        List<String> need = new ArrayList<String>();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            List<String> all = new ArrayList<String>();
            all.add(android.Manifest.permission.CALL_PHONE);
            all.add(android.Manifest.permission.READ_PHONE_STATE);
            all.add(android.Manifest.permission.READ_CALL_LOG);
            if (Build.VERSION.SDK_INT >= 33) {
                all.add("android.permission.POST_NOTIFICATIONS");
            }
            for (int i = 0; i < all.size(); i++) {
                if (checkSelfPermission(all.get(i)) != PackageManager.PERMISSION_GRANTED) {
                    need.add(all.get(i));
                }
            }
        }
        return need.toArray(new String[need.size()]);
    }

    private void turnDeskOn() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            Toast.makeText(this, "Desktop calls need Android 6 or newer.", Toast.LENGTH_LONG).show();
            switchDesk.setChecked(false);
            return;
        }
        if (!Tracking.isOn(this)) {
            // Calls only count while tracking is on.
            Toast.makeText(this, "Switch Tracking on first, then Desktop calls.", Toast.LENGTH_LONG).show();
            switchDesk.setChecked(false);
            return;
        }
        String[] need = deskPermissionsMissing();
        if (need.length > 0) {
            requestPermissions(need, REQ_DESK);
            return;
        }
        setDesk(true);
        askBatteryExemption();
    }

    private void setDesk(boolean on) {
        DeskCalls.setOn(this, on);
        if (on) {
            DeskCalls.setStatus(this, "Starting…");
            DeskCallService.start(this);
            Toast.makeText(this, "Desktop calls ON", Toast.LENGTH_SHORT).show();
        } else {
            DeskCallService.stop(this);
            Toast.makeText(this, "Desktop calls OFF", Toast.LENGTH_SHORT).show();
        }
        if (switchDesk.isChecked() != on) {
            switchDesk.setChecked(on);
        }
        refreshDeskUi();
    }

    /** Without this, many phones stop the app from checking while the screen is off. */
    private void askBatteryExemption() {
        try {
            android.os.PowerManager pm = (android.os.PowerManager) getSystemService(Context.POWER_SERVICE);
            if (pm != null && !pm.isIgnoringBatteryOptimizations(getPackageName())) {
                Intent i = new Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:" + getPackageName()));
                startActivity(i);
            }
        } catch (Throwable ignored) {
            // not offered on this phone
        }
    }

    private void refreshDeskUi() {
        if (txtDesk == null) {
            return;
        }
        if (DeskCalls.isOn(this)) {
            String st = DeskCalls.status(this);
            txtDesk.setText("On. Press Call on the desktop page and this phone dials."
                    + (st.isEmpty() ? "" : "\n" + st));
        } else {
            txtDesk.setText(R.string.desk_off_note);
        }
    }

    private void askTrackingPermissions() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return;
        }
        List<String> need = new ArrayList<String>();
        List<String> all = new ArrayList<String>();
        all.add(android.Manifest.permission.READ_CALL_LOG);
        all.add(android.Manifest.permission.READ_PHONE_STATE);
        all.add(android.Manifest.permission.CALL_PHONE);
        all.add(RecordingFinder.permission());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            all.add("android.permission.READ_PHONE_NUMBERS");
        }
        String[] wanted = all.toArray(new String[all.size()]);
        for (int i = 0; i < wanted.length; i++) {
            if (checkSelfPermission(wanted[i]) != PackageManager.PERMISSION_GRANTED) {
                need.add(wanted[i]);
            }
        }
        if (!need.isEmpty()) {
            askingPerms = true;
            requestPermissions(need.toArray(new String[need.size()]), REQ_TRACK);
        }
    }

    /** Tracking was refused its permissions: say why, and offer the way to fix it. */
    private void explainTrackingPermission() {
        boolean canAskAgain = Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                || shouldShowRequestPermissionRationale(android.Manifest.permission.READ_CALL_LOG)
                || shouldShowRequestPermissionRationale(android.Manifest.permission.READ_PHONE_STATE);
        AlertDialog.Builder b = new AlertDialog.Builder(this)
                .setMessage(R.string.track_needs_perm)
                .setNegativeButton(R.string.btn_cancel, null);
        if (canAskAgain) {
            b.setPositiveButton("Allow", new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int which) {
                    switchTrack.setChecked(true);
                }
            });
        } else {
            b.setPositiveButton("Open settings", new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int which) {
                    openAppSettings();
                }
            });
        }
        b.show();
    }

    private void loadCallSims() {
        callSims = Dialer.sims(this);
        List<String> labels = new ArrayList<String>();
        for (int i = 0; i < callSims.size(); i++) {
            labels.add(callSims.get(i).label);
        }
        int keep = spinnerCallSim.getSelectedItemPosition();
        ArrayAdapter<String> a = new ArrayAdapter<String>(this,
                android.R.layout.simple_spinner_item, labels);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinnerCallSim.setAdapter(a);
        if (keep < 0) {
            keep = getSharedPreferences(PREFS, Context.MODE_PRIVATE).getInt("call_sim", 0);
            String work = Tracking.workSim(this);
            for (int i = 0; i < callSims.size(); i++) {
                if (!work.isEmpty() && work.equals(callSims.get(i).id)) {
                    keep = i;
                }
            }
        }
        if (keep >= 0 && keep < labels.size()) {
            spinnerCallSim.setSelection(keep);
        }
        boolean show = callSims.size() > 1;
        spinnerCallSim.setVisibility(show ? View.VISIBLE : View.GONE);
        lblCallFrom.setVisibility(show ? View.VISIBLE : View.GONE);
    }

    private void placeCall() {
        if (pendingDispo != null) {
            // The last call's outcome comes first.
            showDispoDialog(pendingDispo);
            return;
        }
        String number = Dialer.clean(editDial.getText().toString());
        if (number.replace("+", "").length() < 3) {
            Toast.makeText(this, "Enter a number to call.", Toast.LENGTH_SHORT).show();
            return;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                && checkSelfPermission(android.Manifest.permission.CALL_PHONE)
                != PackageManager.PERMISSION_GRANTED) {
            pendingDial = number;
            requestPermissions(new String[]{android.Manifest.permission.CALL_PHONE,
                    android.Manifest.permission.READ_PHONE_STATE}, REQ_CALL);
            return;
        }
        Dialer.Sim sim = null;
        if (!callSims.isEmpty()) {
            int pos = spinnerCallSim.getSelectedItemPosition();
            sim = callSims.get(pos >= 0 && pos < callSims.size() ? pos : 0);
            getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putInt("call_sim", Math.max(pos, 0)).apply();
        }
        try {
            Dialer.call(this, number, sim);
            // Only calls placed here are tracked; the phone's own dialer stays private.
            Tracking.addDial(this, number);
            if (sim != null) {
                Tracking.setWorkSim(this, sim.id);
            }
        } catch (Throwable t) {
            Toast.makeText(this, "Could not place the call: " + t.getMessage(),
                    Toast.LENGTH_LONG).show();
        }
    }

    // ------------------------------------------------------- dispositions

    /** Looks for a connected app call with no disposition and asks for it. */
    private void checkDisposition(final boolean retry) {
        if (dispoChecking || (dispoDialog != null && dispoDialog.isShowing()) || !hasCallLogPermission()) {
            return;
        }
        dispoChecking = true;
        final Context app = getApplicationContext();
        new Thread(new Runnable() {
            public void run() {
                CallRecord found = null;
                try {
                    List<SimInfo> s = SimResolver.loadSims(app);
                    if (s.isEmpty()) {
                        s.add(new SimInfo());
                    }
                    long from = System.currentTimeMillis() - 24L * 3600L * 1000L;
                    found = Dispo.pending(app, CallLogReader.read(app, from, Long.MAX_VALUE, s));
                } catch (Throwable ignored) {
                    // asked again next time the app opens
                }
                final CallRecord f = found;
                main.post(new Runnable() {
                    public void run() {
                        dispoChecking = false;
                        if (isFinishing()) {
                            return;
                        }
                        pendingDispo = f;
                        if (f != null) {
                            showDispoDialog(f);
                        } else if (retry && justDialed()) {
                            // The call log can take a moment to show a call that just ended.
                            main.postDelayed(new Runnable() {
                                public void run() {
                                    checkDisposition(false);
                                }
                            }, 3000);
                        }
                    }
                });
            }
        }, "dispo-check").start();
    }

    private boolean justDialed() {
        long last = 0;
        for (String d : Tracking.dials(this)) {
            int i = d.lastIndexOf(':');
            try {
                last = Math.max(last, Long.parseLong(d.substring(i + 1)));
            } catch (Throwable ignored) {
                // skip
            }
        }
        return System.currentTimeMillis() - last < 2L * 3600L * 1000L;
    }

    private void showDispoDialog(final CallRecord r) {
        if (dispoDialog != null && dispoDialog.isShowing()) {
            return;
        }
        int pad = dp(20);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, dp(8), pad, 0);

        TextView info = new TextView(this);
        String who = SimInfo.notEmpty(r.contactName) ? r.contactName + " · " : "";
        info.setText(who + r.number + "  ·  " + new SimpleDateFormat("h:mm a", Locale.US)
                .format(new Date(r.dateMillis)) + "  ·  " + CsvCore.durationHms(r.durationSec));
        info.setTextSize(14);
        info.setPadding(0, 0, 0, dp(8));
        box.addView(info);

        final android.widget.RadioGroup group = new android.widget.RadioGroup(this);
        for (int i = 0; i < Dispo.LABELS.length; i++) {
            android.widget.RadioButton rb = new android.widget.RadioButton(this);
            rb.setId(1000 + i);
            rb.setText(Dispo.LABELS[i]);
            rb.setTextSize(16);
            rb.setPadding(dp(4), dp(6), 0, dp(6));
            group.addView(rb);
        }
        box.addView(group);

        final String[] date = {""};
        final Button pickDate = new Button(this);
        pickDate.setText("Pick payment date");
        pickDate.setAllCaps(false);
        pickDate.setVisibility(View.GONE);
        box.addView(pickDate);

        final EditText amount = new EditText(this);
        amount.setHint("Amount paid (₹)");
        amount.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_DECIMAL);
        amount.setVisibility(View.GONE);
        box.addView(amount);

        final EditText right = new EditText(this);
        right.setHint("Right number (optional)");
        right.setInputType(InputType.TYPE_CLASS_PHONE);
        right.setVisibility(View.GONE);
        box.addView(right);

        group.setOnCheckedChangeListener(new android.widget.RadioGroup.OnCheckedChangeListener() {
            public void onCheckedChanged(android.widget.RadioGroup g, int id) {
                String code = Dispo.CODES[id - 1000];
                pickDate.setVisibility("will_pay".equals(code) ? View.VISIBLE : View.GONE);
                amount.setVisibility("partial".equals(code) ? View.VISIBLE : View.GONE);
                right.setVisibility("wrong_number".equals(code) ? View.VISIBLE : View.GONE);
            }
        });
        pickDate.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                final Calendar c = Calendar.getInstance();
                android.app.DatePickerDialog dp = new android.app.DatePickerDialog(MainActivity.this,
                        new android.app.DatePickerDialog.OnDateSetListener() {
                            public void onDateSet(android.widget.DatePicker view, int y, int m, int d) {
                                date[0] = String.format(Locale.US, "%04d-%02d-%02d", y, m + 1, d);
                                Calendar shown = Calendar.getInstance();
                                shown.set(y, m, d);
                                pickDate.setText("Pays on " + new SimpleDateFormat("d MMM yyyy", Locale.US)
                                        .format(shown.getTime()));
                            }
                        }, c.get(Calendar.YEAR), c.get(Calendar.MONTH), c.get(Calendar.DAY_OF_MONTH));
                dp.getDatePicker().setMinDate(System.currentTimeMillis() - 1000L);
                dp.show();
            }
        });

        android.widget.ScrollView scroll = new android.widget.ScrollView(this);
        scroll.addView(box);
        dispoDialog = new AlertDialog.Builder(this)
                .setTitle("How did the call go?")
                .setView(scroll)
                .setCancelable(false)
                .setPositiveButton(R.string.btn_save, null)
                .create();
        dispoDialog.setCanceledOnTouchOutside(false);
        dispoDialog.show();
        dispoDialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                int id = group.getCheckedRadioButtonId();
                if (id < 1000) {
                    Toast.makeText(MainActivity.this, "Pick what happened on the call.", Toast.LENGTH_SHORT).show();
                    return;
                }
                Dispo.Answer a = new Dispo.Answer();
                a.callId = Tracking.callId(r);
                a.code = Dispo.CODES[id - 1000];
                if ("will_pay".equals(a.code)) {
                    if (date[0].isEmpty()) {
                        Toast.makeText(MainActivity.this, "Pick the date he will pay.", Toast.LENGTH_SHORT).show();
                        return;
                    }
                    a.date = date[0];
                } else if ("partial".equals(a.code)) {
                    String amt = amount.getText().toString().trim();
                    double val;
                    try {
                        val = Double.parseDouble(amt);
                    } catch (NumberFormatException e) {
                        val = 0;
                    }
                    if (val <= 0) {
                        Toast.makeText(MainActivity.this, "Enter how much he paid.", Toast.LENGTH_SHORT).show();
                        return;
                    }
                    a.amount = amt;
                } else if ("wrong_number".equals(a.code)) {
                    a.right = right.getText().toString().replaceAll("[^0-9+]", "");
                }
                Dispo.save(MainActivity.this, a);
                pendingDispo = null;
                dispoDialog.dismiss();
                Toast.makeText(MainActivity.this, "Saved: " + Dispo.label(a.code), Toast.LENGTH_SHORT).show();
                syncTracked();
                checkDisposition(false); // another call may still be waiting
            }
        });
    }

    /**
     * Lists today's answered incoming calls on the work SIM so the agent can pick
     * the ones from drivers. Only the picked ones are sent.
     */
    private void showIncomingPicker() {
        if (!hasCallLogPermission()) {
            onPermissionButton();
            return;
        }
        final Context app = getApplicationContext();
        new Thread(new Runnable() {
            public void run() {
                final List<CallRecord> list = new ArrayList<CallRecord>();
                try {
                    List<SimInfo> s = SimResolver.loadSims(app);
                    if (s.isEmpty()) {
                        s.add(new SimInfo());
                    }
                    long from = Days.dayStart(System.currentTimeMillis(), 0, TimeZone.getDefault());
                    List<CallRecord> rows = CallLogReader.read(app, from, Long.MAX_VALUE, s);
                    for (int i = 0; i < rows.size(); i++) {
                        CallRecord r = rows.get(i);
                        if (CsvCore.callCategory(r.type).equals("incoming") && r.durationSec > 0
                                && Tracking.onWorkSim(app, r)) {
                            list.add(r);
                        }
                    }
                } catch (Throwable ignored) {
                    // shown as an empty list
                }
                main.post(new Runnable() {
                    public void run() {
                        if (!isFinishing()) {
                            openIncomingDialog(list);
                        }
                    }
                });
            }
        }, "incoming-list").start();
    }

    private void openIncomingDialog(final List<CallRecord> list) {
        if (list.isEmpty()) {
            Toast.makeText(this, "No answered incoming calls on the work SIM today.",
                    Toast.LENGTH_LONG).show();
            return;
        }
        final java.util.Set<String> chosen = Tracking.chosenIncoming(this);
        String[] labels = new String[list.size()];
        final boolean[] checked = new boolean[list.size()];
        SimpleDateFormat t = new SimpleDateFormat("h:mm a", Locale.US);
        for (int i = 0; i < list.size(); i++) {
            CallRecord r = list.get(i);
            String who = SimInfo.notEmpty(r.contactName) ? r.contactName + " · " : "";
            labels[i] = who + r.number + "  ·  " + t.format(new Date(r.dateMillis))
                    + "  ·  " + CsvCore.durationHms(r.durationSec);
            checked[i] = chosen.contains(Tracking.callId(r));
        }
        new AlertDialog.Builder(this)
                .setTitle("Which incoming calls were drivers?")
                .setMultiChoiceItems(labels, checked, new DialogInterface.OnMultiChoiceClickListener() {
                    public void onClick(DialogInterface d, int which, boolean isChecked) {
                        checked[which] = isChecked;
                    }
                })
                .setPositiveButton(R.string.btn_save, new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        int picked = 0;
                        for (int i = 0; i < list.size(); i++) {
                            String id = Tracking.callId(list.get(i));
                            if (checked[i]) {
                                chosen.add(id);
                                picked++;
                            } else {
                                chosen.remove(id);
                            }
                        }
                        Tracking.setChosenIncoming(MainActivity.this, chosen);
                        Toast.makeText(MainActivity.this, picked + " incoming call(s) will be sent",
                                Toast.LENGTH_SHORT).show();
                        syncTracked();
                    }
                })
                .setNegativeButton(R.string.btn_cancel, null)
                .show();
    }

    /** Syncs tracked calls and recordings in the background, then shows the counts. */
    private void syncTracked() {
        if (trackSyncing || (Tracking.windows(this).isEmpty()
                && Tracking.chosenIncoming(this).isEmpty())) {
            return;
        }
        trackSyncing = true;
        final Context app = getApplicationContext();
        new Thread(new Runnable() {
            public void run() {
                TrackSync.Stats st;
                try {
                    st = TrackSync.run(app);
                } catch (Throwable t) {
                    st = new TrackSync.Stats();
                    st.problem = t.getMessage();
                }
                final TrackSync.Stats fst = st;
                main.post(new Runnable() {
                    public void run() {
                        trackSyncing = false;
                        if (isFinishing()) {
                            return;
                        }
                        if (fst.unauthorised) {
                            backToLogin("Your sign-in expired. Please sign in again.");
                            return;
                        }
                        refreshTrackUi(fst);
                        if (fst.attempts > 0) {
                            refreshMe();
                        }
                    }
                });
            }
        }, "track-sync-ui").start();
    }

    private void refreshTrackUi(TrackSync.Stats st) {
        boolean on = Tracking.isOn(this);
        if (switchTrack.isChecked() != on) {
            switchTrack.setChecked(on);
        }
        StringBuilder sb = new StringBuilder(getString(on ? R.string.track_on_note
                : R.string.track_off_note));
        if (st != null && (on || st.attempts > 0)) {
            sb.append("\nToday (tracked): ").append(st.attempts).append(" attempts · ")
                    .append(st.connected).append(" connected · ")
                    .append(st.recordingsDone).append(" recordings");
        }
        String status = Tracking.status(this);
        if (!status.isEmpty() && !Tracking.windows(this).isEmpty()) {
            sb.append("\n").append(status);
        }
        if (on && !askingPerms && !(hasCallLogPermission() && hasPhonePermission())) {
            sb.append("\nPermission is off, so nothing is being uploaded.");
        }
        if (on && !askingPerms && !RecordingFinder.allowed(this)) {
            sb.append("\nAllow audio access so recordings can be uploaded.");
        }
        boolean recWarn = false;
        if (st != null && on && st.recordingsMissing > 0) {
            recWarn = true;
            sb.append("\n\u26A0 ").append(st.recordingsMissing)
                    .append(" call(s) today have NO recording. Turn on Auto call recording"
                            + " in your phone's Phone app settings.");
        } else if (st != null && on && Boolean.FALSE.equals(st.phoneRecords)) {
            recWarn = true;
            sb.append("\n\u26A0 No call recording found on this phone in the last 7 days."
                    + " Auto call recording is probably OFF.");
        }
        txtTrack.setText(sb.toString());
        txtTrack.setTextColor(recWarn ? 0xFFC62828 : txtTrackColor);
        if (st != null && on) {
            int warned = Tracking.recWarned(this);
            if (st.recordingsMissing < warned) {
                Tracking.setRecWarned(this, st.recordingsMissing); // a new day
            } else if (st.recordingsMissing > warned) {
                Tracking.setRecWarned(this, st.recordingsMissing);
                showRecordingSetup(true);
            }
        }
    }

    private boolean recDialogShowing;

    /**
     * Android lets no app switch on call recording or record calls itself, so this
     * explains where the phone's own setting is and opens the phone's call settings.
     */
    private void showRecordingSetup(boolean missing) {
        if (recDialogShowing || isFinishing()) {
            return;
        }
        recDialogShowing = true;
        String msg = (missing
                ? "A connected call has no recording. The phone's own call recorder is off,"
                        + " so nothing can be uploaded.\n\n"
                : "Recordings are uploaded from the phone's own call recorder. Android does"
                        + " not let this app switch it on, so please do it once now:\n\n")
                + "1. Tap \"Open phone settings\" (or open the Phone / Dialer app > \u22EE > Settings).\n"
                + "2. Open \"Call recording\".\n"
                + "3. Turn on \"Auto record\" / \"Record all calls\".\n"
                + "4. Make a short test call.\n\n"
                + "Samsung: Phone > \u22EE > Settings > Record calls > Auto record calls.\n"
                + "Xiaomi / Redmi / Poco: Phone > \u22EE > Settings > Call recording > Record calls automatically.\n"
                + "Oppo / Realme / OnePlus / Vivo: Phone > \u22EE > Settings > Call recording > Auto record all calls.";
        new AlertDialog.Builder(this)
                .setTitle(missing ? "Recording not found" : "Turn on call recording")
                .setMessage(msg)
                .setCancelable(false)
                .setPositiveButton("Open phone settings", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int which) {
                        recDialogShowing = false;
                        openCallSettings();
                    }
                })
                .setNegativeButton("It is ON", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int which) {
                        recDialogShowing = false;
                        Tracking.setRecSetupSeen(MainActivity.this);
                    }
                })
                .setNeutralButton("Later", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int which) {
                        recDialogShowing = false;
                    }
                })
                .show();
    }

    /** The phone's call settings, else its dialer app, else a hint. */
    private void openCallSettings() {
        Intent[] tries = new Intent[2];
        tries[0] = new Intent("android.telecom.action.SHOW_CALL_SETTINGS");
        tries[1] = null;
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                android.telecom.TelecomManager tm =
                        (android.telecom.TelecomManager) getSystemService(TELECOM_SERVICE);
                String pkg = tm == null ? null : tm.getDefaultDialerPackage();
                if (pkg != null) {
                    tries[1] = getPackageManager().getLaunchIntentForPackage(pkg);
                }
            }
        } catch (Throwable ignored) {
            // fall through to the hint
        }
        for (int i = 0; i < tries.length; i++) {
            if (tries[i] == null) {
                continue;
            }
            try {
                tries[i].addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(tries[i]);
                Toast.makeText(this, "Find \"Call recording\" and turn on auto record.",
                        Toast.LENGTH_LONG).show();
                return;
            } catch (Throwable ignored) {
                // try the next one
            }
        }
        Toast.makeText(this, "Open the Phone app > Settings > Call recording.",
                Toast.LENGTH_LONG).show();
    }

    @Override
    protected void onDestroy() {
        if (exec != null) {
            exec.shutdownNow();
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------ permissions

    private String[] neededPermissions() {
        List<String> p = new ArrayList<String>();
        p.add(android.Manifest.permission.READ_CALL_LOG);
        p.add(android.Manifest.permission.READ_PHONE_STATE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            p.add("android.permission.READ_PHONE_NUMBERS");
        }
        return p.toArray(new String[p.size()]);
    }

    private boolean hasCallLogPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return true;
        }
        return checkSelfPermission(android.Manifest.permission.READ_CALL_LOG)
                == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasPhonePermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            return true;
        }
        return checkSelfPermission(android.Manifest.permission.READ_PHONE_STATE)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void refreshPermissionUi() {
        boolean callLog = hasCallLogPermission();
        boolean phone = hasPhonePermission();
        if ((callLog && phone) || !oldData) {
            cardPermission.setVisibility(View.GONE);
        } else {
            cardPermission.setVisibility(View.VISIBLE);
            txtPermBody.setText(callLog
                    ? "Call log access is on. Phone access is still off, so your SIM name and "
                    + "number may be blank — you can type the number in your profile instead."
                    : getString(R.string.perm_body));
        }
        setActionsEnabled(callLog && !visible.isEmpty());
    }

    private void onPermissionButton() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
            refreshPermissionUi();
            return;
        }
        String[] perms = neededPermissions();
        boolean anyMissing = false;
        boolean anyAskable = false;
        for (int i = 0; i < perms.length; i++) {
            if (checkSelfPermission(perms[i]) == PackageManager.PERMISSION_GRANTED) {
                continue;
            }
            anyMissing = true;
            if (shouldShowRequestPermissionRationale(perms[i])) {
                anyAskable = true;
            }
        }
        if (!anyMissing) {
            refreshPermissionUi();
            return;
        }
        // The rationale check also returns false before the very first prompt, so a
        // permission only counts as permanently denied once the user has been asked.
        SharedPreferences prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        if (prefs.getBoolean("asked_once", false) && !anyAskable) {
            openAppSettings();
            return;
        }
        prefs.edit().putBoolean("asked_once", true).apply();
        requestPermissions(perms, REQ_PERMS);
    }

    private void openAppSettings() {
        Toast.makeText(this, "Enable Call logs and Phone under Permissions.",
                Toast.LENGTH_LONG).show();
        try {
            Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.parse("package:" + getPackageName()));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Throwable t) {
            Toast.makeText(this, "Open Settings > Apps > Call Details Logs > Permissions.",
                    Toast.LENGTH_LONG).show();
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions,
                                           int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_CALL) {
            loadCallSims();
            boolean granted = Build.VERSION.SDK_INT < Build.VERSION_CODES.M
                    || checkSelfPermission(android.Manifest.permission.CALL_PHONE)
                    == PackageManager.PERMISSION_GRANTED;
            if (granted && pendingDial != null) {
                editDial.setText(pendingDial);
                placeCall();
            } else if (!granted) {
                Toast.makeText(this, "Allow Phone calls permission to call from the app.",
                        Toast.LENGTH_LONG).show();
            }
            pendingDial = null;
            return;
        }
        if (requestCode == REQ_TRACK) {
            askingPerms = false;
            loadCallSims();
            if (Tracking.isOn(this) && !(hasCallLogPermission() && hasPhonePermission())) {
                // Tracking cannot work without these, so it does not pretend to.
                Tracking.setOn(this, false);
                AutoUploadService.cancelTracking(this);
                explainTrackingPermission();
            }
            refreshPermissionUi();
            refreshTrackUi(null);
            if (Tracking.isOn(this) && !Tracking.recSetupSeen(this)) {
                showRecordingSetup(false);
            }
            simsLoaded = false;
            reload();
            syncTracked();
            return;
        }
        if (requestCode == REQ_DESK) {
            if (deskPermissionsMissing().length == 0
                    || (Build.VERSION.SDK_INT >= 33 && deskPermissionsMissing().length == 1
                    && deskPermissionsMissing()[0].equals("android.permission.POST_NOTIFICATIONS"))) {
                // Notifications refused still works: the service just has no visible note.
                setDesk(true);
                askBatteryExemption();
            } else {
                switchDesk.setChecked(false);
                Toast.makeText(this, "Desktop calls need the Phone and Call log permissions.",
                        Toast.LENGTH_LONG).show();
            }
            return;
        }
        if (requestCode == REQ_PERMS) {
            refreshPermissionUi();
            if (hasCallLogPermission()) {
                simsLoaded = false;
                reload();
            }
        }
    }

    // ----------------------------------------------------------- date ranges

    /** Today, or a range inside the last seven days. */
    private void buildRangeSpinner() {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        List<String> labels = new ArrayList<String>();
        labels.add(Days.label(now, 0, tz));
        labels.add(getString(R.string.range_pick));
        spinnerRange.setAdapter(dropdown(labels));
        spinnerRange.setSelection(rangePos);

        // Oldest first, so From reads top to bottom the way a calendar does.
        List<String> days = new ArrayList<String>();
        for (int i = 0; i < Days.WINDOW; i++) {
            days.add(Days.shortLabel(now, daysAgo(i), tz));
        }
        spinnerFrom.setAdapter(dropdown(days));
        spinnerFrom.setSelection(fromIdx);
        spinnerTo.setAdapter(dropdown(days));
        spinnerTo.setSelection(toIdx);
        rangeBuiltFor = Days.key(now, tz);
    }

    private ArrayAdapter<String> dropdown(List<String> labels) {
        ArrayAdapter<String> a = new ArrayAdapter<String>(this,
                android.R.layout.simple_spinner_item, labels);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        return a;
    }

    /** Position in the From and To dropdowns to "how many days back". */
    private static int daysAgo(int index) {
        return Days.WINDOW - 1 - index;
    }

    private void showRangeRow() {
        rowRange.setVisibility(oldData && rangePos == RANGE_PICK ? View.VISIBLE : View.GONE);
    }

    /** @return {from inclusive, to exclusive} for the current selection. */
    private long[] currentRange() {
        TimeZone tz = TimeZone.getDefault();
        long now = System.currentTimeMillis();
        if (rangePos == RANGE_PICK) {
            return new long[]{Days.dayStart(now, daysAgo(fromIdx), tz),
                    Days.dayStart(now, daysAgo(toIdx) - 1, tz)};
        }
        return new long[]{Days.dayStart(now, 0, tz), Long.MAX_VALUE};
    }

    // ------------------------------------------------------- upload reminder

    /** Shows the older of yesterday and today when it has not been uploaded. */
    private void refreshPendingBanner() {
        if (!oldData) {
            // Tracking uploads by itself; a reminder here only confused people.
            cardPending.setVisibility(View.GONE);
            return;
        }
        int pending = UploadState.pendingDaysAgo(this);
        if (pending < 0) {
            cardPending.setVisibility(View.GONE);
            Notifier.cancel(this);
            return;
        }
        txtPending.setText("Upload pending for "
                + Days.phrase(System.currentTimeMillis(), pending, TimeZone.getDefault()));
        cardPending.setVisibility(View.VISIBLE);
    }

    // ------------------------------------------------------------- load flow

    private void reload() {
        if (!hasCallLogPermission()) {
            if (!oldData) {
                txtCount.setText(Tracking.isOn(this) ? "Allow call log access to see today's calls here." : "Turn on tracking to see today's calls here.");
                txtBreakdown.setVisibility(View.GONE);
            }
            return;
        }
        if (busy) {
            reloadQueued = true;
            return;
        }
        reloadQueued = false;
        busy = true;
        txtCount.setText("Reading call log…");
        setActionsEnabled(false);

        final long[] range = currentRange();
        final Context app = getApplicationContext();
        final boolean needSims = !simsLoaded;

        exec.execute(new Runnable() {
            public void run() {
                List<SimInfo> foundSims = sims;
                String foundLine1 = line1;
                List<CallRecord> rows;
                String error = null;
                int skipped = 0;
                try {
                    if (needSims) {
                        foundSims = SimResolver.loadSims(app);
                        if (foundSims.isEmpty()) {
                            // Always keep one entry so there is somewhere to type a number.
                            foundSims.add(new SimInfo());
                        }
                        foundLine1 = SimResolver.line1Number(app);
                    }
                    rows = CallLogReader.read(app, range[0], range[1], foundSims);
                    skipped = CallLogReader.lastSkippedCount;
                } catch (Throwable t) {
                    rows = new ArrayList<CallRecord>();
                    error = t.getMessage() == null ? t.toString() : t.getMessage();
                }
                final List<SimInfo> fSims = foundSims;
                final String fLine1 = foundLine1;
                final List<CallRecord> fRows = rows;
                final String fError = error;
                final int fSkipped = skipped;
                main.post(new Runnable() {
                    public void run() {
                        onLoaded(needSims, fSims, fLine1, fRows, fError, fSkipped);
                    }
                });
            }
        });
    }

    private void onLoaded(boolean simsWereLoaded, List<SimInfo> foundSims, String foundLine1,
                          List<CallRecord> rows, String error, int skipped) {
        busy = false;
        if (isFinishing()) {
            return;
        }
        if (reloadQueued) {
            // The dates moved on while this was being read; it is already stale.
            reload();
            return;
        }
        if (error != null) {
            txtCount.setText("Could not read the call log: " + error);
            setActionsEnabled(false);
            return;
        }
        if (simsWereLoaded) {
            sims = foundSims;
            line1 = foundLine1;
            simsLoaded = true;
            setSimSpinner(sims);
        }
        loaded.clear();
        loaded.addAll(rows);
        lastSkipped = skipped;
        applySimFilter();
    }

    /** Narrows the loaded rows to the chosen SIM. No re-query needed. */
    private void applySimFilter() {
        visible.clear();
        int pos = spinnerSim.getSelectedItemPosition();
        if (pos <= 0 || pos - 1 >= sims.size()) {
            visible.addAll(loaded);
        } else {
            SimInfo want = sims.get(pos - 1);
            for (int i = 0; i < loaded.size(); i++) {
                CallRecord r = loaded.get(i);
                if (SimMatcher.match(sims, r.phoneAccountId) == want) {
                    visible.add(r);
                }
            }
        }
        SimMatcher.applyProfile(visible, sims, profile, line1);
        refreshCounts();
        refreshPreview();
    }

    private void refreshCounts() {
        Summary s = Summary.of(visible);
        StringBuilder sb = new StringBuilder();
        if (s.total == 0) {
            sb.append("No calls on this date.");
        } else {
            sb.append(s.total).append(s.total == 1 ? " call" : " calls");
            String range = s.range(TimeZone.getDefault());
            if (range.length() > 0) {
                sb.append("   ·   ").append(range);
            }
        }
        txtCount.setText(sb.toString());

        StringBuilder b = new StringBuilder();
        if (s.total > 0) {
            b.append(s.breakdown());
            b.append("\nTalk time ").append(CsvCore.durationHms(s.totalDurationSec));
        }
        if (lastSkipped > 0) {
            if (b.length() > 0) {
                b.append('\n');
            }
            b.append(lastSkipped).append(lastSkipped == 1
                    ? " call skipped (no usable number)"
                    : " calls skipped (no usable number)");
        }
        txtBreakdown.setText(b.toString());
        txtBreakdown.setVisibility(b.length() == 0 ? View.GONE : View.VISIBLE);
        setActionsEnabled(!visible.isEmpty());
    }

    private void refreshPreview() {
        if (visible.isEmpty()) {
            txtPreview.setText(getString(R.string.preview_empty));
            return;
        }
        CsvCore core = new CsvCore(TimeZone.getDefault());
        StringBuilder sb = new StringBuilder();
        sb.append(CsvCore.headerLine()).append('\n');
        int n = Math.min(PREVIEW_ROWS, visible.size());
        for (int i = 0; i < n; i++) {
            sb.append(core.row(visible.get(i), profile)).append('\n');
        }
        if (visible.size() > n) {
            sb.append("… ").append(visible.size() - n).append(" more rows");
        }
        txtPreview.setText(sb.toString());
    }

    // ---------------------------------------------------------------- profile

    /** The account is the single source of truth; nothing here is editable. */
    private void loadProfile() {
        if (session == null) {
            return;
        }
        Profile fromAccount = session.profile();
        profile.name = fromAccount.name;
        profile.id = fromAccount.id;
        profile.defaultNumber = fromAccount.defaultNumber;
        profile.simNumbers.clear();
    }

    private void setActionsEnabled(boolean enabled) {
        btnExport.setEnabled(enabled);
        btnUpload.setEnabled(enabled);
    }

    /**
     * The profile: who is signed in (read only: the admin owns these, so nobody
     * can quietly file calls under someone else) and the latest upload the server
     * has from them, refreshed every time the app opens or uploads.
     */
    private void showProfileDialog() {
        final View v = getLayoutInflater().inflate(R.layout.dialog_profile, null);
        fillProfile(v);
        v.findViewById(R.id.btnSignOut).setOnClickListener(new View.OnClickListener() {
            public void onClick(View b) {
                if (profileDialog != null) {
                    profileDialog.dismiss();
                }
                confirmSignOut();
            }
        });
        v.findViewById(R.id.btnOldData).setOnClickListener(new View.OnClickListener() {
            public void onClick(View b) {
                if (profileDialog != null) {
                    profileDialog.dismiss();
                }
                openOldData();
            }
        });
        v.findViewById(R.id.btnCheckUpdate).setOnClickListener(new View.OnClickListener() {
            public void onClick(View b) {
                checkForUpdate(true);
            }
        });
        profileDialog = new AlertDialog.Builder(this).setView(v).create();
        profileDialog.show();
        refreshMe();
    }

    private void fillProfile(View v) {
        MeCache me = MeCache.load(this);
        ((TextView) v.findViewById(R.id.txtAvatar)).setText(initials(profile.name, profile.id));
        setText(v, R.id.txtProfileName, profile.name);
        ((TextView) v.findViewById(R.id.txtProfileId)).setText("ID  " + (SimInfo.notEmpty(profile.id) ? profile.id : "—"));
        String contact = SimInfo.notEmpty(profile.defaultNumber) ? profile.defaultNumber : "";
        if (session != null && SimInfo.notEmpty(session.email)) {
            contact += (contact.isEmpty() ? "" : "  ·  ") + session.email;
        }
        setText(v, R.id.txtProfileContact, contact);
        String last = me.lastUploadText();
        ((TextView) v.findViewById(R.id.txtLastUpload)).setText(last.isEmpty()
                ? "Nothing uploaded yet"
                : "Last upload  " + last);
        ((TextView) v.findViewById(R.id.txtStatToday)).setText("Today\n" + me.todayCalls + " calls · "
                + me.todayConnected + " connected");
        ((TextView) v.findViewById(R.id.txtStatWeek)).setText("Last 7 days\n" + me.weekCalls + " calls · "
                + me.weekConnected + " connected");
        ((TextView) v.findViewById(R.id.txtVersion)).setText("App version " + UpdateChecker.installedName(this));
    }

    private static void setText(View parent, int id, String value) {
        TextView t = (TextView) parent.findViewById(id);
        t.setText(SimInfo.notEmpty(value) ? value : "—");
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density + 0.5f);
    }

    // ------------------------------------------------------------ SIM chooser

    private void setSimSpinner(List<SimInfo> list) {
        List<String> labels = new ArrayList<String>();
        labels.add(getString(R.string.sim_all));
        for (int i = 0; i < list.size(); i++) {
            SimInfo s = list.get(i);
            // Same words as the sim_slot column, so what you pick and what you
            // read in the data line up.
            String slot = CsvCore.simSlotName(s.slotIndex);
            String carrier = SimInfo.notEmpty(s.carrierName) ? s.carrierName : s.displayName;
            String label = slot.isEmpty() ? s.label()
                    : Character.toUpperCase(slot.charAt(0)) + slot.substring(1);
            if (SimInfo.notEmpty(carrier)) {
                label = label + " — " + carrier;
            }
            labels.add(label);
        }
        simReady = false;
        ArrayAdapter<String> a = new ArrayAdapter<String>(this,
                android.R.layout.simple_spinner_item, labels);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinnerSim.setAdapter(a);
        spinnerSim.setSelection(0);
        // A single SIM phone has nothing to choose between.
        boolean show = oldData && list.size() > 1;
        spinnerSim.setVisibility(show ? View.VISIBLE : View.GONE);
        lblSim.setVisibility(show ? View.VISIBLE : View.GONE);
    }

    // --------------------------------------------------------------- exporting

    private String suggestedFileName() {
        SimpleDateFormat f = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US);
        return "call_log_" + f.format(new Date()) + ".csv";
    }

    private void startExport() {
        if (busy) {
            return;
        }
        if (!hasCallLogPermission()) {
            onPermissionButton();
            return;
        }
        if (visible.isEmpty()) {
            Toast.makeText(this, "Nothing to export for this date.", Toast.LENGTH_SHORT).show();
            return;
        }
        SimMatcher.applyProfile(visible, sims, profile, line1);

        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("text/csv");
        i.putExtra(Intent.EXTRA_TITLE, suggestedFileName());
        try {
            startActivityForResult(i, REQ_CREATE_DOC);
        } catch (Throwable t) {
            Toast.makeText(this, "No file picker available on this device.",
                    Toast.LENGTH_LONG).show();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_CREATE_DOC) {
            return;
        }
        if (resultCode != RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        writeCsv(data.getData());
    }

    private void writeCsv(final Uri uri) {
        busy = true;
        setActionsEnabled(false);
        txtCount.setText("Writing CSV…");
        final Context app = getApplicationContext();
        final List<CallRecord> snapshot = new ArrayList<CallRecord>(visible);
        final Profile p = profile;

        exec.execute(new Runnable() {
            public void run() {
                String error = null;
                int written = 0;
                OutputStream os = null;
                BufferedWriter w = null;
                try {
                    try {
                        // "wt" truncates first, which matters when the user picks an
                        // existing file. Not every provider accepts the mode.
                        os = app.getContentResolver().openOutputStream(uri, "wt");
                    } catch (Throwable modeUnsupported) {
                        os = app.getContentResolver().openOutputStream(uri);
                    }
                    if (os == null) {
                        throw new IllegalStateException("could not open the chosen file");
                    }
                    w = new BufferedWriter(new OutputStreamWriter(os, "UTF-8"), 32 * 1024);
                    CsvCore core = new CsvCore(TimeZone.getDefault());
                    w.write(CsvCore.headerLine());
                    w.write(CsvCore.EOL);
                    for (int i = 0; i < snapshot.size(); i++) {
                        w.write(core.row(snapshot.get(i), p));
                        w.write(CsvCore.EOL);
                        written++;
                    }
                    w.flush();
                } catch (Throwable t) {
                    error = t.getMessage() == null ? t.toString() : t.getMessage();
                } finally {
                    closeQuietly(w);
                    closeQuietly(os);
                }
                final String fError = error;
                final int fWritten = written;
                main.post(new Runnable() {
                    public void run() {
                        busy = false;
                        if (isFinishing()) {
                            return;
                        }
                        setActionsEnabled(!visible.isEmpty());
                        if (fError != null) {
                            txtCount.setText("Export failed: " + fError);
                            Toast.makeText(MainActivity.this, "Export failed",
                                    Toast.LENGTH_LONG).show();
                        } else {
                            txtCount.setText("Exported " + fWritten
                                    + (fWritten == 1 ? " row" : " rows"));
                            offerToOpen(fWritten);
                        }
                    }
                });
            }
        });
    }

    // ----------------------------------------------------- opening the CSV

    /** After a save: open the file in a spreadsheet app, or just carry on. */
    private void offerToOpen(int rows) {
        new AlertDialog.Builder(this)
                .setTitle(R.string.export_done_title)
                .setMessage("Saved " + rows + (rows == 1 ? " row." : " rows.")
                        + " You can open it now in another app, or just leave it saved.")
                .setPositiveButton(R.string.btn_open, new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int which) {
                        openInAnotherApp();
                    }
                })
                .setNegativeButton(R.string.btn_done, null)
                .show();
    }

    /**
     * Writes the same CSV to the app's cache and opens it in whatever the phone
     * has - a spreadsheet, a text editor, Drive. Nothing is uploaded by this.
     */
    private void openInAnotherApp() {
        if (busy || visible.isEmpty()) {
            Toast.makeText(this, "Nothing to open for this date.",
                    Toast.LENGTH_SHORT).show();
            return;
        }
        SimMatcher.applyProfile(visible, sims, profile, line1);

        java.io.File dir = new java.io.File(getCacheDir(), CsvProvider.DIR);
        java.io.File file = new java.io.File(dir, suggestedFileName());
        BufferedWriter w = null;
        try {
            if (!dir.exists() && !dir.mkdirs()) {
                throw new java.io.IOException("could not create the preview folder");
            }
            // Only ever keep the newest preview around.
            java.io.File[] old = dir.listFiles();
            if (old != null) {
                for (int i = 0; i < old.length; i++) {
                    old[i].delete();
                }
            }
            w = new BufferedWriter(new OutputStreamWriter(
                    new java.io.FileOutputStream(file), "UTF-8"), 32 * 1024);
            CsvCore core = new CsvCore(TimeZone.getDefault());
            w.write(CsvCore.headerLine());
            w.write(CsvCore.EOL);
            for (int i = 0; i < visible.size(); i++) {
                w.write(core.row(visible.get(i), profile));
                w.write(CsvCore.EOL);
            }
            w.flush();
        } catch (Throwable t) {
            closeQuietly(w);
            String m = t.getMessage() == null ? t.toString() : t.getMessage();
            txtCount.setText("Could not open the CSV: " + m);
            return;
        }
        closeQuietly(w);

        Uri uri = CsvProvider.uriFor(file.getName());
        Intent view = new Intent(Intent.ACTION_VIEW);
        view.setDataAndType(uri, "text/csv");
        view.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            startActivity(Intent.createChooser(view, getString(R.string.btn_open)));
        } catch (Throwable t) {
            Toast.makeText(this, "No app on this phone can open a CSV.",
                    Toast.LENGTH_LONG).show();
        }
    }

    // ------------------------------------------------------------- uploading

    private void confirmSignOut() {
        new AlertDialog.Builder(this)
                .setTitle(R.string.menu_signout)
                .setMessage("Sign out of " + (SimInfo.notEmpty(session.email)
                        ? session.email : "this account") + "?")
                .setPositiveButton(R.string.menu_signout,
                        new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int which) {
                                Session.signOut(MainActivity.this);
                                goToLogin();
                            }
                        })
                .setNegativeButton(R.string.btn_cancel, null)
                .show();
    }

    private void backToLogin(String why) {
        Session.signOut(this);
        Toast.makeText(this, why, Toast.LENGTH_LONG).show();
        goToLogin();
    }

    /**
     * Clears the stack on the way out. Without the flags a stale MainActivity can
     * still be sitting behind the login screen, which is both confusing and a way
     * back into data the revoked session should no longer reach.
     */
    private void goToLogin() {
        // Tracking belongs to the person signed in; it stops with them.
        Tracking.setOn(this, false);
        AutoUploadService.cancelTracking(this);
        Intent i = new Intent(this, LoginActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK
                | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(i);
        finish();
    }

    /**
     * Sends the visible rows to the backend in batches, so one oversized request
     * cannot fail the whole upload and progress can be shown as it goes.
     */
    private void startUpload() {
        if (busy) {
            return;
        }
        if (!hasCallLogPermission()) {
            onPermissionButton();
            return;
        }
        if (session == null || !session.isSignedIn()) {
            backToLogin(getString(R.string.cloud_not_setup));
            return;
        }
        if (visible.isEmpty()) {
            Toast.makeText(this, "Nothing to upload for this date.", Toast.LENGTH_SHORT).show();
            return;
        }
        SimMatcher.applyProfile(visible, sims, profile, line1);

        busy = true;
        setActionsEnabled(false);

        final List<CallRecord> snapshot = new ArrayList<CallRecord>(visible);
        final Profile p = profile;
        final Session s = session;
        final Context app = getApplicationContext();
        final long[] range = currentRange();

        exec.execute(new Runnable() {
            public void run() {
                final Uploader.Result r = Uploader.send(s, snapshot, p, new Uploader.Progress() {
                    public void sent(final int done, final int total) {
                        main.post(new Runnable() {
                            public void run() {
                                if (!isFinishing()) {
                                    txtCount.setText("Uploading " + done + " of " + total + "…");
                                }
                            }
                        });
                    }
                });
                if (r.ok()) {
                    UploadState.markCovered(app, range[0], range[1]);
                }
                main.post(new Runnable() {
                    public void run() {
                        busy = false;
                        if (isFinishing()) {
                            return;
                        }
                        setActionsEnabled(!visible.isEmpty());
                        if (r.unauthorised) {
                            backToLogin("Your sign-in expired. Please sign in again.");
                            return;
                        }
                        refreshPendingBanner();
                        if (r.error != null) {
                            txtCount.setText("Upload failed after " + r.sent + " rows: " + r.error);
                            Toast.makeText(MainActivity.this, "Upload failed",
                                    Toast.LENGTH_LONG).show();
                        } else {
                            refreshMe();
                            txtCount.setText("Uploaded " + r.sent
                                    + (r.sent == 1 ? " row" : " rows") + " to the server");
                            Toast.makeText(MainActivity.this, "Uploaded " + r.sent + " rows",
                                    Toast.LENGTH_LONG).show();
                        }
                    }
                });
            }
        });
    }

    private static void closeQuietly(java.io.Closeable c) {
        if (c == null) {
            return;
        }
        try {
            c.close();
        } catch (Throwable ignored) {
            // nothing useful to do
        }
    }
}
