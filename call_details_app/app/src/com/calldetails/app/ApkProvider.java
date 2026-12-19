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
 * Hands a downloaded update to Android's package installer, read only. Same idea
 * as CsvProvider; kept separate so each serves exactly one folder and one type.
 */
public class ApkProvider extends ContentProvider {

    public static final String AUTHORITY = "com.calldetails.app.apk";
    static final String DIR = "updates";
    static final String MIME = "application/vnd.android.package-archive";

    public static Uri uriFor(String fileName) {
        return Uri.parse("content://" + AUTHORITY + "/" + fileName);
    }

    static File dir(android.content.Context ctx) {
        return new File(ctx.getCacheDir(), DIR);
    }

    private File fileFor(Uri uri) {
        String name = uri.getLastPathSegment();
        if (name == null || name.contains("/") || name.contains("\\") || name.contains("..")) {
            return null;
        }
        return new File(dir(getContext()), name);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws java.io.FileNotFoundException {
        if (mode != null && !mode.equals("r")) {
            throw new SecurityException("This file is read only.");
        }
        File f = fileFor(uri);
        if (f == null || !f.isFile()) {
            throw new java.io.FileNotFoundException(String.valueOf(uri));
        }
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection,
                        String[] selectionArgs, String sortOrder) {
        File f = fileFor(uri);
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
        return MIME;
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
