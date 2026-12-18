package com.calldetails.app;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;

/**
 * Hands the preview CSV to another app.
 *
 * Android has refused file:// URIs across app boundaries since API 24, and the
 * usual answer - FileProvider - lives in AndroidX, which this build deliberately
 * does not depend on. This is the same idea in about sixty lines: it serves one
 * directory, read only, and only to whoever was granted permission on the intent.
 */
public class CsvProvider extends ContentProvider {

    public static final String AUTHORITY = "com.calldetails.app.csv";
    /** Where the preview file is written, under the app's own cache. */
    static final String DIR = "preview";

    public static Uri uriFor(String fileName) {
        return Uri.parse("content://" + AUTHORITY + "/" + fileName);
    }

    /** The single file this provider is allowed to serve. */
    static File fileFor(android.content.Context ctx, Uri uri) {
        String name = uri.getLastPathSegment();
        if (name == null || name.contains("/") || name.contains("\\") || name.contains("..")) {
            return null;
        }
        return new File(new File(ctx.getCacheDir(), DIR), name);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws java.io.FileNotFoundException {
        // Read only: nothing outside this app has any reason to write here.
        if (mode != null && !mode.equals("r")) {
            throw new SecurityException("This file is read only.");
        }
        File f = fileFor(getContext(), uri);
        if (f == null || !f.isFile()) {
            throw new java.io.FileNotFoundException(String.valueOf(uri));
        }
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    /**
     * Spreadsheet apps ask for the display name and size before opening, and show
     * a blank or broken entry when they get nothing back.
     */
    @Override
    public Cursor query(Uri uri, String[] projection, String selection,
                        String[] selectionArgs, String sortOrder) {
        File f = fileFor(getContext(), uri);
        if (f == null || !f.isFile()) {
            return null;
        }
        String[] cols = projection != null ? projection
                : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        Object[] values = new Object[cols.length];
        for (int i = 0; i < cols.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) {
                values[i] = f.getName();
            } else if (OpenableColumns.SIZE.equals(cols[i])) {
                values[i] = f.length();
            }
        }
        MatrixCursor c = new MatrixCursor(cols, 1);
        c.addRow(values);
        return c;
    }

    @Override
    public String getType(Uri uri) {
        return "text/csv";
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException();
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] args) {
        throw new UnsupportedOperationException();
    }
}
