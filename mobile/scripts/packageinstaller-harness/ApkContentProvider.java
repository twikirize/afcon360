package space.pamoja.ci.packageinstallerharness;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.List;

public final class ApkContentProvider extends ContentProvider {
    private static final String MIME_TYPE = "application/vnd.android.package-archive";
    private static final String[] DEFAULT_COLUMNS = {
        OpenableColumns.DISPLAY_NAME,
        OpenableColumns.SIZE
    };

    @Override
    public boolean onCreate() {
        return true;
    }

    private File resolveApk(Uri uri) throws FileNotFoundException {
        try {
            List<String> segments = uri.getPathSegments();
            if (segments.size() != 2 || !"apk".equals(segments.get(0))) {
                throw new FileNotFoundException("Unsupported APK content URI: " + uri);
            }

            String name = segments.get(1);
            if (!name.matches("[A-Za-z0-9._-]+\\.apk")) {
                throw new FileNotFoundException("Invalid APK fixture name");
            }

            File directory = new File(getContext().getFilesDir(), "apks").getCanonicalFile();
            File file = new File(directory, name).getCanonicalFile();
            if (!directory.equals(file.getParentFile()) || !file.isFile() || !file.canRead()) {
                throw new FileNotFoundException("APK fixture is missing or unreadable: " + name);
            }
            return file;
        } catch (IOException error) {
            FileNotFoundException wrapped = new FileNotFoundException(error.getMessage());
            wrapped.initCause(error);
            throw wrapped;
        }
    }

    @Override
    public Cursor query(
        Uri uri,
        String[] projection,
        String selection,
        String[] selectionArgs,
        String sortOrder
    ) {
        try {
            File file = resolveApk(uri);
            String[] columns = projection == null ? DEFAULT_COLUMNS : projection;
            MatrixCursor cursor = new MatrixCursor(columns, 1);
            Object[] row = new Object[columns.length];
            for (int index = 0; index < columns.length; index++) {
                if (OpenableColumns.DISPLAY_NAME.equals(columns[index])) {
                    row[index] = file.getName();
                } else if (OpenableColumns.SIZE.equals(columns[index])) {
                    row[index] = file.length();
                }
            }
            cursor.addRow(row);
            return cursor;
        } catch (FileNotFoundException error) {
            return null;
        }
    }

    @Override
    public String getType(Uri uri) {
        return MIME_TYPE;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) {
            throw new FileNotFoundException("APK fixtures are read-only");
        }
        return ParcelFileDescriptor.open(resolveApk(uri), ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("Read-only APK fixture provider");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Read-only APK fixture provider");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("Read-only APK fixture provider");
    }
}
