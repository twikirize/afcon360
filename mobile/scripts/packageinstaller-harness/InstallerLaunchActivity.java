package space.pamoja.ci.packageinstallerharness;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;

public final class InstallerLaunchActivity extends Activity {
    private static final String TAG = "PamojaInstallerHarness";
    private static final String AUTHORITY =
        "space.pamoja.ci.packageinstallerharness.apks";
    private static final String MIME_TYPE =
        "application/vnd.android.package-archive";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        String apkName = getIntent().getStringExtra("apk_name");
        if (apkName == null || !apkName.matches("[A-Za-z0-9._-]+\\.apk")) {
            Log.e(TAG, "HARNESS_INSTALL_LAUNCH_FAILED: missing or invalid apk_name");
            finish();
            return;
        }

        Uri apkUri = new Uri.Builder()
            .scheme("content")
            .authority(AUTHORITY)
            .appendPath("apk")
            .appendPath(apkName)
            .build();

        Intent installer = new Intent(Intent.ACTION_INSTALL_PACKAGE);
        installer.setDataAndType(apkUri, MIME_TYPE);
        installer.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);

        try {
            Log.i(TAG, "Launching system PackageInstaller for " + apkName);
            startActivity(installer);
            Log.i(TAG, "HARNESS_INSTALL_LAUNCH_OK: " + apkUri);
        } catch (RuntimeException error) {
            Log.e(TAG, "HARNESS_INSTALL_LAUNCH_FAILED: " + apkUri, error);
        } finally {
            finish();
        }
    }
}
