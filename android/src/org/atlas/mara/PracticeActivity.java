package org.atlas.mara;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Context;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputFilter;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.Date;

public final class PracticeActivity extends Activity {
    private static final int INK = Color.rgb(23, 45, 39);
    private static final int GREEN = Color.rgb(29, 91, 71);
    private static final String[] STATUSES = {"Safe", "Need Help", "SOS"};
    private static final int STATUS_START = 100;
    private EditText name;
    private EditText message;
    private RadioGroup status;
    private TextView feedback;
    private LinearLayout history;
    private Reports reports;
    private AdvisoryClassifier classifier;

    @Override
    public void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        reports = new Reports(this);
        classifier = AdvisoryClassifier.load(getAssets());
        ScrollView screen = new ScrollView(this);
        screen.setBackgroundColor(Color.rgb(245, 247, 243));
        screen.setFillViewport(true);
        screen.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        LinearLayout content = column();
        content.setPadding(dp(20), dp(20), dp(20), dp(20));
        screen.addView(content);
        setContentView(screen);

        content.addView(text("MaRa", 16));
        content.addView(text("Family safety check-in", 30));
        content.addView(text("Practice mode · Use fictional details only. Check-ins stay on this phone. No alerts are sent.", 16));

        TextView nameLabel = text("Display name", 16);
        nameLabel.setLabelFor(110);
        content.addView(nameLabel);
        name = field("e.g. Sample Household", 80);
        name.setId(110);
        name.setSingleLine(true);
        content.addView(name);

        content.addView(text("Safety status", 16));
        status = new RadioGroup(this);
        status.setId(111);
        for (int index = 0; index < STATUSES.length; index++) {
            RadioButton option = new RadioButton(this);
            option.setId(STATUS_START + index);
            option.setText(STATUSES[index]);
            option.setTextSize(16);
            option.setMinHeight(dp(48));
            option.setButtonTintList(ColorStateList.valueOf(GREEN));
            status.addView(option);
        }
        content.addView(status);

        TextView messageLabel = text("Message (optional)", 16);
        messageLabel.setLabelFor(112);
        content.addView(messageLabel);
        message = field("Add a fictional update", 500);
        message.setId(112);
        message.setMinLines(2);
        content.addView(message);

        Button save = new Button(this);
        save.setText("Save check-in");
        save.setTextColor(Color.WHITE);
        save.setBackgroundTintList(ColorStateList.valueOf(GREEN));
        save.setMinHeight(dp(48));
        save.setOnClickListener(view -> save());
        content.addView(save);
        feedback = text("", 15);
        feedback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        content.addView(feedback);
        content.addView(text("Recent check-ins on this phone", 22));
        history = column();
        content.addView(history);
        renderHistory();
    }

    private void save() {
        String displayName = name.getText().toString().trim();
        int selection = status.getCheckedRadioButtonId() - STATUS_START;
        if (displayName.isEmpty()) {
            name.setError("Enter a display name.");
            name.requestFocus();
            return;
        }
        if (selection < 0 || selection >= STATUSES.length) {
            feedback.setText("Choose a safety status.");
            return;
        }
        ContentValues values = new ContentValues();
        values.put("name", displayName);
        values.put("status", STATUSES[selection]);
        values.put("message", message.getText().toString().trim());
        values.put("created_at", System.currentTimeMillis());
        try {
            reports.getWritableDatabase().insertOrThrow("check_ins", null, values);
        } catch (android.database.sqlite.SQLiteException error) {
            feedback.setText("Could not save the check-in. Try again.");
            return;
        }
        name.setText("");
        status.clearCheck();
        message.setText("");
        feedback.setText("Check-in saved on this phone.");
        renderHistory();
    }

    private void renderHistory() {
        history.removeAllViews();
        try (Cursor rows = reports.getReadableDatabase().query("check_ins",
                new String[]{"name", "status", "message", "created_at"},
                null, null, null, null, "id DESC", "25")) {
            if (rows.getCount() == 0) {
                history.addView(text("No check-ins yet.", 16));
            }
            while (rows.moveToNext()) {
                String reportMessage = rows.getString(2);
                history.addView(text(rows.getString(0) + " · " + rows.getString(1), 17));
                if (!reportMessage.isEmpty()) history.addView(text(reportMessage, 16));
                String category = classifier.suggest(reportMessage);
                if (category != null) history.addView(text("AI suggestion · " + category, 14));
                history.addView(text(java.text.DateFormat.getDateTimeInstance().format(new Date(rows.getLong(3))), 14));
            }
        } catch (android.database.sqlite.SQLiteException error) {
            history.addView(text("Could not open check-in history.", 16));
        }
    }

    private EditText field(String hint, int limit) {
        EditText input = new EditText(this);
        input.setHint(hint);
        input.setTextSize(16);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(limit)});
        return input;
    }

    private TextView text(String value, int size) {
        TextView label = new TextView(this);
        label.setText(value);
        label.setTextSize(size);
        label.setTextColor(INK);
        label.setPadding(0, dp(6), 0, dp(6));
        return label;
    }

    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private int dp(int pixels) {
        return Math.round(pixels * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onDestroy() {
        reports.close();
        super.onDestroy();
    }

    private static final class Reports extends SQLiteOpenHelper {
        Reports(Context context) {
            super(context, "mara-practice.sqlite3", null, 1);
        }

        @Override
        public void onCreate(SQLiteDatabase db) {
            db.execSQL("CREATE TABLE check_ins (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                    + "status TEXT NOT NULL, message TEXT NOT NULL, created_at INTEGER NOT NULL)");
        }

        @Override
        public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
            throw new IllegalStateException("No upgrade path for this schema version");
        }
    }
}
