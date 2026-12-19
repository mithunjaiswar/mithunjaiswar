import com.calldetails.app.UpdateInfo;

public class UpdateInfoTest {
    static int fails;

    static void check(String what, boolean ok) {
        if (!ok) {
            fails++;
            System.out.println("FAIL " + what);
        }
    }

    public static void main(String[] a) throws Exception {
        UpdateInfo u = new UpdateInfo();
        u.versionCode = 6;
        u.apkUrl = "/call-details-logs-v5.apk";
        u.sha256 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
        String server = "https://call-details-app.vercel.app";
        check("newer", u.isNewerThan(5));
        check("same not newer", !u.isNewerThan(6));
        check("relative", "https://call-details-app.vercel.app/call-details-logs-v5.apk".equals(u.resolvedUrl(server)));
        check("relative, trailing slash", "https://call-details-app.vercel.app/call-details-logs-v5.apk".equals(u.resolvedUrl(server + "/")));
        u.apkUrl = "https://evil.example.com/x.apk";
        check("other host refused", u.resolvedUrl(server) == null);
        u.apkUrl = "http://call-details-app.vercel.app/x.apk";
        check("http refused", u.resolvedUrl(server) == null);
        u.apkUrl = "//evil.example.com/x.apk";
        check("scheme-relative other host refused", u.resolvedUrl(server) == null);
        u.sha256 = "short";
        u.apkUrl = "/x.apk";
        check("no hash, no update", !u.isNewerThan(1));
        byte[] d = java.security.MessageDigest.getInstance("SHA-256").digest("abc".getBytes("UTF-8"));
        check("hex", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad".equals(UpdateInfo.hex(d)));
        if (fails > 0) {
            System.exit(1);
        }
        System.out.println("UpdateInfoTest: all passed");
    }
}
